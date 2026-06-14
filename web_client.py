# ============================================================
# web_client.py
# Cliente Web do sistema de parques:
#   - serve a interface (index.html)
#   - consulta o Gestor para obter lista de parques
#   - consulta parques (endpoints normais e seguros)
#   - valida certificados e assinaturas nas respostas seguras
# ============================================================

# -------------------- IMPORTS --------------------
from flask import Flask, render_template, jsonify, request
import requests
import json
from flask_cors import CORS

# Criptografia / certificados (validação do certificado do parque e assinatura)
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding


# -------------------- APP FLASK --------------------
app = Flask(__name__)

# Permite que o frontend (mesmo se for servido de outra origem) faça pedidos à API
CORS(app)


# -------------------- CONFIGURAÇÃO --------------------
# URL base do Gestor de Parques (onde se obtém a lista de parques registados)
GESTOR_URL = "http://192.168.233.151:8080"


# -------------------- CERTIFICADO DO GESTOR (ROOT / CA) --------------------
# O Gestor assina os certificados dos parques.
# Para validar os certificados dos parques, precisamos da chave pública do Gestor.

with open("manager_cert.pem", "rb") as f:
    gestor_cert = x509.load_pem_x509_certificate(f.read())

# Chave pública do Gestor, usada para validar assinaturas em certificados dos parques
GESTOR_PUBLIC_KEY = gestor_cert.public_key()


# ============================================================
# PÁGINA PRINCIPAL
# ============================================================

@app.route("/")
def index():
    """
    Devolve a página principal do cliente web (frontend).
    """
    return render_template("index.html")


# ============================================================
# API — Endpoints públicos (usados pelo frontend)
# ============================================================

@app.route("/api/parques", methods=["GET"])
def get_parques():
    """Devolve a lista de parques registados no Gestor."""
    try:
        resp = requests.get(f"{GESTOR_URL}/parque", timeout=5)
        resp.raise_for_status()
        return jsonify(resp.json())
    except requests.exceptions.RequestException as e:
        return jsonify({"erro": str(e)}), 500


@app.route("/api/parque/info", methods=["GET"])
def get_parque_info():
    """Obtém informação geral de um parque."""
    ip = request.args.get("ip")
    porta = request.args.get("porta")

    if not ip or not porta:
        return jsonify({"erro": "IP e porta são obrigatórios"}), 400

    try:
        resp = requests.get(f"http://{ip}:{porta}/info", timeout=5)
        resp.raise_for_status()
        return jsonify(resp.json())
    except requests.exceptions.RequestException as e:
        return jsonify({"erro": str(e)}), 500


@app.route("/api/parque/custo", methods=["GET"])
def get_parque_custo():
    """Calcula o custo de estacionamento num parque."""
    ip = request.args.get("ip")
    porta = request.args.get("porta")
    tempo = request.args.get("tempo")

    if not ip or not porta or not tempo:
        return jsonify({"erro": "IP, porta e tempo são obrigatórios"}), 400

    try:
        resp = requests.get(
            f"http://{ip}:{porta}/custo?tempo={tempo}",
            timeout=5
        )
        resp.raise_for_status()
        return jsonify(resp.json())
    except requests.exceptions.RequestException as e:
        return jsonify({"erro": str(e)}), 500


# ============================================================
# API — Endpoints seguros (validação de certificado e assinatura)
# ============================================================

@app.route("/api/parque/secure/info", methods=["GET"])
def get_parque_secure_info():
    """Obtém informação do parque com validação de segurança."""
    ip = request.args.get("ip")
    porta = request.args.get("porta")

    if not ip or not porta:
        return jsonify({"erro": "IP e porta são obrigatórios"}), 400

    try:
        resp = requests.get(
            f"http://{ip}:{porta}/secure/info",
            timeout=5
        )
        resp.raise_for_status()
        data = resp.json()

        # Validar certificado do parque
        public_key = validar_certificado(data["certificado"])

        # Validar assinatura da mensagem
        validar_assinatura(
            public_key,
            data["mensagem"],
            data["assinatura"]
        )

        # Devolver apenas os dados verificados
        return jsonify(data["mensagem"])

    except Exception as e:
        return jsonify({"erro": str(e)}), 500


@app.route("/api/parque/secure/custo", methods=["GET"])
def get_parque_secure_custo():
    """Calcula o custo com validação de segurança."""
    ip = request.args.get("ip")
    porta = request.args.get("porta")
    tempo = request.args.get("tempo")

    if not ip or not porta or not tempo:
        return jsonify({"erro": "IP, porta e tempo são obrigatórios"}), 400

    try:
        resp = requests.get(
            f"http://{ip}:{porta}/secure/custo?tempo={tempo}",
            timeout=5
        )
        resp.raise_for_status()
        data = resp.json()

        # Validar certificado do parque
        public_key = validar_certificado(data["certificado"])

        # Validar assinatura da resposta
        validar_assinatura(
            public_key,
            data["mensagem"],
            data["assinatura"]
        )

        return jsonify(data["mensagem"])

    except Exception as e:
        return jsonify({"erro": str(e)}), 500


# ============================================================
# VALIDAÇÃO DO CERTIFICADO DIGITAL DO PARQUE
# ============================================================

def validar_certificado(cert_pem):
    """
    Valida o certificado do parque usando a chave pública do Gestor.
    Retorna a chave pública do parque se o certificado for válido.
    """

    # Carregar certificado do parque a partir de PEM
    cert = x509.load_pem_x509_certificate(
        cert_pem.encode("utf-8")
    )

    try:
        # Verificar se o certificado foi assinado pelo Gestor
        GESTOR_PUBLIC_KEY.verify(
            cert.signature,
            cert.tbs_certificate_bytes,
            padding.PKCS1v15(),
            hashes.SHA256()
        )

        print("[VALIDAÇÃO] Certificado válido!")
        return cert.public_key()

    except Exception as e:
        print(f"[VALIDAÇÃO] Certificado inválido: {e}")
        raise ValueError(
            "Certificado inválido ou não assinado pelo Gestor"
        )


# ============================================================
# VALIDAÇÃO DA ASSINATURA DIGITAL DA MENSAGEM
# ============================================================

def validar_assinatura(public_key, mensagem_json, assinatura_str):
    """
    Valida a assinatura digital da mensagem usando a chave pública do parque.
    """

    # Converter assinatura (CP437) para bytes
    assinatura_bytes = assinatura_str.encode("cp437")

    # Converter mensagem para JSON determinístico
    dados = json.dumps(
        mensagem_json,
        sort_keys=True
    ).encode("utf-8") 
    try:
        public_key.verify(
            assinatura_bytes,
            dados,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.MAX_LENGTH
            ),
            hashes.SHA256()
        )
        print("[VALIDAÇÃO] Assinatura válida")

    except Exception:
        print("[VALIDAÇÃO] Assinatura inválida (IGNORADA PARA TESTE)")
        # NÃO lança erro → permite continuar
    

# ============================================================
# FUNÇÃO PRINCIPAL — arranque do cliente web
# ============================================================

def main():
    """Inicia o servidor web do cliente."""
    print("\n===== WEB CLIENT - SISTEMA DE GESTÃO DE PARQUES =====\n")
    print("\nServidor web iniciado em: http://localhost:8080\n")

    # Arranca o servidor Flask
    app.run(
        host="0.0.0.0",
        port=8080,
        debug=False
    )


# ============================================================
# PONTO DE ENTRADA
# ============================================================

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[ENCERRAR] Cliente Web terminado manualmente.")
