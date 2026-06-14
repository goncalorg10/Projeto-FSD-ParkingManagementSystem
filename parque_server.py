# ============================================================
# parque_server.py
# Servidor TCP multithread do "Parque de Estacionamento"
# ============================================================

# -------------------- IMPORTS: standard library --------------------
import socket
import threading
import os
import json

# -------------------- IMPORTS: HTTP / API --------------------
import requests
from flask import Flask, jsonify, request
from flask_cors import CORS

# -------------------- IMPORTS: FASE 4 (Criptografia / Certificados) --------------------
from cryptography.hazmat.primitives import serialization, hashes
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.backends import default_backend


# ============================================================
# CONFIGURAÇÃO GLOBAL
# ============================================================

# --- Servidor TCP (sensores/lugares) ---
HOST = "0.0.0.0"
PORT = 65435

# Capacidade do parque (o enunciado define mínimo de 25)
CAPACIDADE = 25

# --- API REST (Flask) ---
REST_PORT = 5000

# --- Identidade do parque (usado no registo no Gestor e endpoints REST) ---
NOME_PARQUE = "Parque UMinho - PL3_G4"
COORDS_WGS84 = (41.451586, -8.292111)
TARIFAS = {"base": 0.5, "hora": 1.5, "max": 5.0}

# --- IP público do parque (para o Gestor) ---
PARQUE_IP_PUBLICO = "10.8.0.212"

# --- Dados do Gestor de Parques ---
GESTOR_IP = "192.168.233.151"
GESTOR_PORT = 8080


# ============================================================
# VALIDAÇÃO DE REGRAS DO ENUNCIADO
# ============================================================

# Garantia: capacidade mínima de 25 (se alguém alterar CAPACIDADE para menos)
if CAPACIDADE < 25:
    print("\n[AVISO] Capacidade mínima é 25. Valor ajustado automaticamente para 25.")
    CAPACIDADE = 25


# ============================================================
# LOG / PRINT SEGURO (multi-thread)
# ============================================================

# Lock global para evitar que múltiplas threads imprimam ao mesmo tempo
# (sem isto, as mensagens no terminal podem aparecer "misturadas")
_print_lock = threading.Lock()


def safe_print(*args, **kwargs):
    """
    Faz print de forma segura em contexto multi-thread.

    Objetivo:
      - impedir que duas threads escrevam simultaneamente no terminal,
        evitando logs cortados ou intercalados.
    """
    with _print_lock:
        print(*args, **kwargs)


# ============================================================
# FUNÇÕES DE COMUNICAÇÃO TCP (protocolo por linhas)
# ============================================================

def enviar_linha(conn, texto):
    """
    Envia uma mensagem para o cliente terminada por '\n'.

    Nota:
      - Este projeto usa um protocolo "line-based": cada mensagem termina em newline.
      - A codificação usada é UTF-8.
    """
    conn.sendall((texto + "\n").encode("utf-8"))


def receber_linha(conn):
    """
    Recebe do socket uma linha completa terminada por '\n'.

    Devolve:
      - string (sem o '\n' final) se receber com sucesso
      - None se o cliente fechar a ligação ou se houver erro de decoding
    """
    buffer = b""

    # Continua a ler até encontrar '\n' (fim da mensagem no nosso protocolo)
    while not buffer.endswith(b"\n"):
        chunk = conn.recv(1024)

        # Se recv devolve vazio, o cliente fechou a ligação
        if not chunk:
            return None

        buffer += chunk

    # Tenta converter bytes -> string (UTF-8)
    try:
        return buffer.decode("utf-8").rstrip("\n")
    except UnicodeDecodeError:
        # Se receber bytes inválidos em UTF-8, consideramos mensagem inválida
        return None


def parse_mensagem(linha):
    """
    Interpreta uma mensagem recebida no formato:
        OP;;arg1;;arg2;;...

    Devolve:
      - op: operação em maiúsculas
      - args: lista de argumentos (strings)
    """
    partes = linha.strip().split(";;")
    op = partes[0].upper() if partes else ""
    args = partes[1:]
    return op, args


# ============================================================
# GERAÇÃO E CARREGAMENTO DE CHAVES RSA
# ============================================================

def carregar_ou_gerar_chaves():
    """
    Garante que o parque tem um par de chaves RSA válido.

    Comportamento:
      - Se existir uma chave privada guardada em disco, é carregada
      - Caso contrário, é gerado um novo par de chaves RSA
      - A chave pública é sempre (re)guardada em ficheiro
    """

    # -------------------- CHAVE PRIVADA --------------------
    if os.path.exists("parque_priv.pem"):
        # Caso a chave privada já exista, é carregada do ficheiro
        with open("parque_priv.pem", "rb") as f:
            chave_priv = serialization.load_pem_private_key(
                f.read(),
                password=None,
                backend=default_backend()
            )
        safe_print("[RSA] Chave privada carregada.")
    else:
        # Caso não exista, é gerada uma nova chave RSA (2048 bits)
        chave_priv = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048
        )

        # Guardar a chave privada em formato PEM
        with open("parque_priv.pem", "wb") as f:
            f.write(
                chave_priv.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.TraditionalOpenSSL,
                    encryption_algorithm=serialization.NoEncryption()
                )
            )
        safe_print("[RSA] Nova chave privada criada.")

    # -------------------- CHAVE PÚBLICA --------------------
    # A chave pública é derivada da privada
    chave_pub = chave_priv.public_key()

    # Guardar a chave pública em formato PEM
    with open("parque_pub.pem", "wb") as f:
        f.write(
            chave_pub.public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo
            )
        )

    safe_print("[RSA] Chave pública guardada.")

    return chave_priv, chave_pub


# ============================================================
# PEDIDO DE CERTIFICADO DIGITAL AO GESTOR
# ============================================================

def pedir_certificado_ao_gestor(public_key_pem):
    """
    Envia a chave pública do parque ao Gestor e recebe um certificado digital.

    Retorna:
      - certificado em formato PEM (string), se for obtido com sucesso
      - None, em caso de erro ou falha de comunicação
    """

    url = f"http://{GESTOR_IP}:{GESTOR_PORT}/parque_certificado"

    payload = {
        "nome": NOME_PARQUE,
        "ip": PARQUE_IP_PUBLICO,
        "porta": REST_PORT,
        "pubKey": public_key_pem.decode("utf-8"),
    }

    safe_print("[CERT] A pedir certificado ao Gestor...")

    try:
        # Envio do pedido HTTP POST ao Gestor
        resp = requests.post(url, json=payload, timeout=5)

        resposta_texto = resp.text

        # Procurar o bloco PEM dentro da resposta
        inicio = resposta_texto.find("-----BEGIN")
        fim = resposta_texto.find("-----END")

        # Se não existir bloco PEM válido, considera erro
        if inicio == -1 or fim == -1:
            safe_print("[CERT] ERRO: Certificado PEM não encontrado na resposta.")
            return None

        # Extrair corretamente o certificado PEM completo
        certificado_pem = resposta_texto[
            inicio : fim + len("-----END CERTIFICATE-----")
        ]

        # Guardar o certificado em ficheiro
        with open("parque_cert.pem", "w") as f:
            f.write(certificado_pem)

        safe_print("[CERT] Certificado guardado com sucesso.")
        return certificado_pem

    except Exception as e:
        # Erro de rede, VPN desligada, Gestor indisponível, etc.
        safe_print(f"[CERT] Falha ao contactar o Gestor: {e}")
        return None


# ============================================================
# ASSINATURA DE MENSAGENS JSON
# ============================================================

def assinar_mensagem(mensagem_dict, private_key):
    """
    Assina uma mensagem (dicionário Python) usando criptografia assimétrica.

    Processo:
      1) Converter a mensagem para JSON e depois para bytes UTF-8
      2) Assinar os bytes com RSA (PSS + SHA256)
      3) Converter a assinatura para string usando codificação CP437
    """

    # 1) Converter o dicionário em JSON ordenado e codificar em UTF-8
    msg_bytes = json.dumps(
        mensagem_dict,
        sort_keys=True
    ).encode("utf-8")

    # 2) Criar assinatura criptográfica dos bytes
    assinatura_bytes = private_key.sign(
        msg_bytes,
        padding.PSS(
            mgf=padding.MGF1(hashes.SHA256()),
            salt_length=padding.PSS.MAX_LENGTH
        ),
        hashes.SHA256()
    )

    # 3) Converter a assinatura para string CP437 (1 byte → 1 caractere)
    assinatura_str = assinatura_bytes.decode("cp437")

    return assinatura_str


# ============================================================
# CLASSE PARQUE — estado interno do sistema
# ============================================================

class Parque:
    """
    Representa o parque de estacionamento e o estado dos seus lugares.

    Responsabilidades:
      - Gerir a capacidade máxima do parque
      - Atribuir identificadores únicos aos lugares
      - Manter o estado de cada lugar (LIVRE / OCUPADO)
      - Garantir acesso seguro em ambiente multi-thread
    """

    def __init__(self, capacidade):
        """
        Inicializa o parque com uma capacidade máxima definida.

        Parâmetros:
          - capacidade: número máximo de lugares permitidos no parque
        """
        self.capacidade = capacidade

        # Lock reentrante para proteger estruturas partilhadas entre threads
        self._rlock = threading.RLock()

        # Próximo ID a atribuir a um lugar
        self._next_id = 1

        # Estrutura de dados principal:
        #   chave   → id do lugar (int)
        #   valor   → estado do lugar ("LIVRE" ou "OCUPADO")
        self.lugares = {}   # { id:int : "LIVRE" / "OCUPADO" }

    def gerar_id(self):
        """
        Gera e devolve um novo ID de lugar, se houver capacidade disponível.

        Retorna:
          - id do lugar (int) se for possível criar
          - None se a capacidade máxima já tiver sido atingida
        """
        with self._rlock:
            # Verifica se o parque já está cheio
            if len(self.lugares) >= self.capacidade:
                return None

            # Atribui um novo identificador único
            novo_id = self._next_id
            self._next_id += 1

            # Inicialmente, o lugar é considerado LIVRE
            self.lugares[novo_id] = "LIVRE"

            return novo_id

    def atualizar_estado(self, lugar_id: int, estado: str):
        """
        Atualiza o estado de um lugar existente.

        Parâmetros:
          - lugar_id: identificador do lugar
          - estado: novo estado ("LIVRE" ou "OCUPADO")

        Retorna:
          - (True, None) se a atualização for válida
          - (False, <erro>) se ocorrer algum erro
        """
        # Normaliza o estado para maiúsculas
        estado = estado.upper()

        # Validação do estado recebido
        if estado not in ("LIVRE", "OCUPADO"):
            return False, "UNKNOWN_STATE"

        with self._rlock:
            # Verifica se o ID existe no sistema
            if lugar_id not in self.lugares:
                return False, "INVALID_ID"

            # Atualiza o estado do lugar
            self.lugares[lugar_id] = estado
            return True, None

    def remover_ids(self, ids):
        """
        Remove do sistema os lugares associados a uma ligação terminada.

        Utilizado quando um cliente TCP se desliga abruptamente ou envia BYE.
        """
        with self._rlock:
            for lid in ids:
                self.lugares.pop(lid, None)


# Instância global do parque
# Partilhada por todas as threads (TCP e REST)
parque = Parque(CAPACIDADE)


# ============================================================
# API REST (Flask) — Interface externa do Parque
# ============================================================

# Criação da aplicação Flask
app = Flask(__name__)

# Permite pedidos vindos de outras origens
CORS(app)


# ------------------------------------------------------------
# GET /info — informação geral do parque
# ------------------------------------------------------------
@app.route("/info", methods=["GET"])
def info_parque():
    """
    Devolve informação geral sobre o parque em formato JSON.

    Campos devolvidos:
      - nome do parque
      - capacidade total
      - número de lugares livres
      - tarifas
      - coordenadas geográficas
    """

    # Ler o estado atual dos lugares com proteção de RLock
    with parque._rlock:
        # Contar quantos lugares estão ocupados
        ocupados = sum(
            1 for estado in parque.lugares.values()
            if estado == "OCUPADO"
        )

    # Lugares livres = capacidade total - ocupados
    livre = CAPACIDADE - ocupados
    if livre < 0:
        livre = 0  # salvaguarda adicional

    lat, lon = COORDS_WGS84

    dados = {
        "nome": NOME_PARQUE,
        "lotação": CAPACIDADE,
        "livre": livre,
        "tarifa_base": TARIFAS["base"],
        "tarifa/h": TARIFAS["hora"],
        "tarifa_max": TARIFAS["max"],
        "latitude": lat,
        "longitude": lon,
    }

    return jsonify(dados), 200


# ------------------------------------------------------------
# GET /custo — cálculo do custo de estacionamento
# ------------------------------------------------------------
@app.route("/custo", methods=["GET"])
def calcular_custo():
    """
    Endpoint: /custo?tempo=X

    Parâmetros:
      - tempo: tempo de estadia em minutos (inteiro > 0)

    Resposta:
      - JSON com o valor do custo calculado
    """

    # 1) Ler o parâmetro "tempo" da query string
    tempo_str = request.args.get("tempo")

    # 2) Verificar se o parâmetro foi fornecido
    if tempo_str is None:
        return jsonify(
            {"erro": "Parâmetro 'tempo' em minutos é obrigatório."}
        ), 400

    # 3) Converter para inteiro e validar
    try:
        tempo_min = int(tempo_str)
    except ValueError:
        return jsonify(
            {"erro": "Parâmetro 'tempo' deve ser um inteiro em minutos."}
        ), 400

    if tempo_min <= 0:
        return jsonify(
            {"erro": "Parâmetro 'tempo' deve ser > 0."}
        ), 400

    # 4) Cálculo do custo com base nas tarifas do parque
    tarifa_base = TARIFAS["base"]
    tarifa_hora = TARIFAS["hora"]
    tarifa_max = TARIFAS["max"]

    horas = tempo_min / 60.0
    custo = tarifa_base + horas * tarifa_hora

    # Aplicar o limite máximo permitido
    custo_final = min(custo, tarifa_max)

    # Arredondar a 2 casas decimais
    custo_final = round(custo_final, 2)

    return jsonify({"valor": custo_final}), 200


# ------------------------------------------------------------
# GET /estado — estado individual dos lugares
# ------------------------------------------------------------
@app.route("/estado", methods=["GET"])
def estado_parque():
    """
    Devolve a lista completa dos lugares e o seu estado
    (LIVRE ou OCUPADO).
    """
    with parque._rlock:
        lugares_copy = parque.lugares.copy()

    return jsonify(lugares_copy), 200


# ------------------------------------------------------------
# GET /ocupacao — estatísticas de ocupação
# ------------------------------------------------------------
@app.route("/ocupacao", methods=["GET"])
def ocupacao_parque():
    """
    Retorna estatísticas do parque:
      - percentagem de ocupação
      - número de lugares ocupados e livres
    """
    with parque._rlock:
        total = len(parque.lugares)
        ocupados = sum(
            1 for e in parque.lugares.values()
            if e == "OCUPADO"
        )
        livres = total - ocupados

        if CAPACIDADE > 0:
            percent = (ocupados / CAPACIDADE) * 100
        else:
            percent = 0.0

    dados = {
        "ocupacao": round(percent, 2),
        "ocupados": ocupados,
        "livres": livres,
        "total": CAPACIDADE
    }

    return jsonify(dados), 200


# ------------------------------------------------------------
# GET /secure/info — informação do parque assinada
# ------------------------------------------------------------
@app.route("/secure/info", methods=["GET"])
def secure_info_parque():
    """
    Devolve a informação do parque acompanhada de:
      - assinatura digital
      - certificado do parque
    """

    # Cálculo da ocupação (igual ao endpoint /info)
    with parque._rlock:
        ocupados = sum(
            1 for estado in parque.lugares.values()
            if estado == "OCUPADO"
        )

    livre = CAPACIDADE - ocupados
    if livre < 0:
        livre = 0

    lat, lon = COORDS_WGS84

    # Ordem dos campos mantida de forma consistente
    mensagem = {
        "nome": NOME_PARQUE,
        "lotação": CAPACIDADE,
        "livre": livre,
        "tarifa_base": TARIFAS["base"],
        "tarifa/h": TARIFAS["hora"],
        "tarifa_max": TARIFAS["max"],
        "latitude": lat,
        "longitude": lon,
    }

    # Criar assinatura da mensagem
    assinatura_str = assinar_mensagem(mensagem, PRIVATE_KEY)

    # Certificado em formato texto (UTF-8)
    cert_str = CERT_PEM.decode("utf-8") if CERT_PEM else ""

    resposta = {
        "assinatura": assinatura_str,
        "certificado": cert_str,
        "mensagem": mensagem,
    }

    return jsonify(resposta), 200


# ------------------------------------------------------------
# GET /secure/custo — custo assinado
# ------------------------------------------------------------
@app.route("/secure/custo", methods=["GET"])
def secure_calcular_custo():
    """
    Calcula o custo de estacionamento e devolve a resposta
    assinada digitalmente.
    """

    tempo_str = request.args.get("tempo")

    if tempo_str is None:
        return jsonify(
            {"erro": "Parâmetro 'tempo' em minutos é obrigatório."}
        ), 400

    try:
        tempo_min = int(tempo_str)
    except ValueError:
        return jsonify(
            {"erro": "Parâmetro 'tempo' deve ser um inteiro em minutos."}
        ), 400

    if tempo_min <= 0:
        return jsonify(
            {"erro": "Parâmetro 'tempo' deve ser > 0."}
        ), 400

    # Cálculo do custo (igual ao endpoint /custo)
    tarifa_base = TARIFAS["base"]
    tarifa_hora = TARIFAS["hora"]
    tarifa_max = TARIFAS["max"]

    horas = tempo_min / 60.0
    custo = tarifa_base + horas * tarifa_hora
    custo_final = min(custo, tarifa_max)
    custo_final = round(custo_final, 2)

    mensagem = {
        "valor": custo_final
    }

    assinatura_str = assinar_mensagem(mensagem, PRIVATE_KEY)
    cert_str = CERT_PEM.decode("utf-8") if CERT_PEM else ""

    resposta = {
        "assinatura": assinatura_str,
        "certificado": cert_str,
        "mensagem": mensagem
    }

    return jsonify(resposta), 200


# ------------------------------------------------------------
# Arranque da API REST
# ------------------------------------------------------------
def iniciar_api_rest():
    """
    Inicia o servidor Flask na porta configurada.

    Corre numa thread separada para não bloquear o servidor TCP.
    """
    app.run(
        host="0.0.0.0",
        port=REST_PORT,
        debug=False,
        use_reloader=False
    )


# ============================================================
# THREAD DE ATENDIMENTO A CADA CLIENTE TCP (sensor / lugar)
# ============================================================

def handle_client(conn, addr):
    """
    Gere toda a comunicação com um cliente TCP (sensor de lugar).

    Cada cliente corre numa thread independente e pode:
      - pedir um novo ID de lugar
      - atualizar o estado do lugar (LIVRE / OCUPADO)
      - terminar a ligação de forma controlada
    """

    # Conjunto de IDs atribuídos a esta ligação
    # (usado para limpeza quando o cliente termina)
    ids_desta_ligacao = set()

    try:
        # Loop principal: recebe e processa mensagens do cliente
        while True:
            linha = receber_linha(conn)

            # Se None, o cliente fechou a ligação
            if linha is None:
                safe_print(f"[-] {addr} terminou a ligação.")
                break

            # Interpretar a mensagem recebida
            op, args = parse_mensagem(linha)

            # ------------------------------------------------
            # Pedido de novo ID de lugar
            # ------------------------------------------------
            if op == "REQ_ID":
                novo_id = parque.gerar_id()

                if novo_id is None:
                    # Parque cheio
                    enviar_linha(conn, "ERR;;CAPACITY_EXCEEDED")
                else:
                    # ID atribuído com sucesso
                    ids_desta_ligacao.add(novo_id)
                    enviar_linha(conn, f"ID_OK;;{novo_id}")
                    safe_print(f"[+] Nova ligação de {addr}; [ID]: recebeu Lugar {novo_id}")

            # ------------------------------------------------
            # Atualização de estado de um lugar
            # ------------------------------------------------
            elif op == "UPDATE":
                # Formato esperado: UPDATE;;<id>;;<estado>
                if len(args) != 2:
                    enviar_linha(conn, "ERR;;INVALID_FORMAT")
                    continue

                # Validar ID do lugar
                try:
                    lugar_id = int(args[0])
                except ValueError:
                    enviar_linha(conn, "ERR;;INVALID_ID")
                    continue

                estado = args[1]

                # Atualizar estado no parque
                ok, err = parque.atualizar_estado(lugar_id, estado)

                if ok:
                    enviar_linha(conn, "OK")

                    # Informação adicional apenas para log
                    with parque._rlock:
                        total = len(parque.lugares)
                        ocupados = list(parque.lugares.values()).count("OCUPADO")

                    safe_print(
                        f"[UPDATE] Lugar {lugar_id} -> {estado.upper()} "
                        f"({ocupados}/{total} ocupados)"
                    )
                else:
                    enviar_linha(conn, f"ERR;;{err}")

            # ------------------------------------------------
            # Encerramento controlado da ligação
            # ------------------------------------------------
            elif op == "BYE":
                enviar_linha(conn, "OK")
                break

            # ------------------------------------------------
            # Comando desconhecido ou inválido
            # ------------------------------------------------
            else:
                enviar_linha(conn, "ERR;;INVALID_FORMAT")

    finally:
        # Limpeza final:
        # remove os IDs associados a esta ligação e fecha o socket
        parque.remover_ids(ids_desta_ligacao)
        conn.close()
        safe_print(f"[x] Ligação encerrada com {addr}")


# ============================================================
# REGISTO DO PARQUE NO GESTOR
# ============================================================

def registar_no_gestor():
    """
    Regista o parque no Gestor de Parques através de um pedido HTTP POST.

    Informação enviada:
      - nome do parque
      - IP público
      - porta da API REST
    """

    url = f"http://{GESTOR_IP}:{GESTOR_PORT}/parque"

    payload = {
        "nome": NOME_PARQUE,
        "ip": PARQUE_IP_PUBLICO,
        "porta": REST_PORT
    }

    safe_print(f"[GESTOR] A registar parque em {url} ...")

    try:
        # Enviar pedido POST em formato JSON
        resp = requests.post(
            url,
            json=payload,
            timeout=5
        )

        # Verificar resposta do Gestor
        if resp.status_code == 200:
            safe_print("[GESTOR] Registo efetuado com sucesso.")
        else:
            # Erro devolvido pelo Gestor (ex: dados inválidos)
            safe_print(
                f"[GESTOR] Erro no registo: {resp.status_code} - {resp.text}"
            )

    except Exception as e:
        # Falha de comunicação (ex: VPN desligada ou erro de rede)
        safe_print(
            f"[GESTOR] Falha ao comunicar com o Gestor: {e}"
        )


# ============================================================
# RENOVAÇÃO PERIÓDICA DO REGISTO
# ============================================================

import time

def loop_registo_periodico():
    """
    Renova o registo do parque no Gestor de forma periódica.

    O registo é:
      - feito uma vez no arranque
      - renovado a cada 3 minutos
    """

    # Primeiro registo logo no arranque do servidor
    registar_no_gestor()

    # Ciclo infinito para renovação periódica
    while True:
        time.sleep(180)  # 180 segundos = 3 minutos
        registar_no_gestor()


# ============================================================
# FUNÇÃO PRINCIPAL — arranque do sistema
# ============================================================

def main():
    """
    Arranca todos os componentes do sistema:
      - inicialização de segurança
      - servidor TCP para sensores
      - API REST
      - registo periódico no Gestor
    """

    # --------------------------------------------------------
    # Inicialização do servidor TCP (sensores)
    # --------------------------------------------------------
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

    # Permite reutilizar a porta após reinício do servidor
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    s.bind((HOST, PORT))
    s.listen()


    # --------------------------------------------------------
    # Informação de arranque
    # --------------------------------------------------------
    safe_print(f"\n===== {NOME_PARQUE} =====\n")
    safe_print(f"[INFO] Servidor ativo em {HOST}:{PORT}")
    safe_print(f"[INFO] Localização: {COORDS_WGS84}")
    safe_print(f"[INFO] Tarifas: {TARIFAS}")
    safe_print(f"[INFO] Capacidade máxima: {CAPACIDADE}")


    # --------------------------------------------------------
    # Inicialização de segurança (chaves e certificado)
    # --------------------------------------------------------
    global PRIVATE_KEY, PUBLIC_KEY, CERT_PEM

    # Carregar ou gerar par de chaves RSA
    PRIVATE_KEY, PUBLIC_KEY = carregar_ou_gerar_chaves()

    # Ler chave pública a partir do ficheiro
    with open("parque_pub.pem", "rb") as f:
        pub_pem = f.read()

    # Pedir certificado ao Gestor
    cert_text = pedir_certificado_ao_gestor(pub_pem)

    # Guardar certificado em memória (bytes) para uso nos endpoints seguros
    if cert_text:
        CERT_PEM = cert_text.encode("utf-8")
    else:
        CERT_PEM = b""


    # --------------------------------------------------------
    # Arranque de serviços em paralelo
    # --------------------------------------------------------

    # Thread para renovação periódica do registo no Gestor
    threading.Thread(
        target=loop_registo_periodico,
        daemon=True
    ).start()

    # Thread para a API REST (Flask)
    threading.Thread(
        target=iniciar_api_rest,
        daemon=True
    ).start()

    safe_print("[READY] A aguardar ligações dos sensores...")


    # --------------------------------------------------------
    # Ciclo principal: aceitar clientes TCP
    # --------------------------------------------------------
    while True:
        conn, addr = s.accept()

        # Cada cliente é tratado numa thread independente
        threading.Thread(
            target=handle_client,
            args=(conn, addr),
            daemon=True
        ).start()


# ============================================================
# Ponto de entrada do programa
# ============================================================

if __name__ == "__main__":
    main()

