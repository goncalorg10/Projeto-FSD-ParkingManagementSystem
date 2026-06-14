# ============================================================
# lugar_simulator.py
# Simulador automático de Lugares (clientes TCP)
#
# Cada instância deste programa simula vários sensores
# que comunicam com o servidor do parque via TCP.
# ============================================================

# -------------------- IMPORTS --------------------
import socket
import threading
import time
import random


# ============================================================
# CONFIGURAÇÃO DO SIMULADOR
# ============================================================

# Endereço do servidor do parque
PARQUE_IP   = "10.8.0.212"   # IP do servidor (VPN)
PARQUE_PORT = 65435         # Porta TCP do servidor

# Parâmetros da simulação
N_LUGARES = 25              # Número de lugares simulados
INTERVALO = 10.0            # Intervalo (segundos) entre verificações
PO = 0.07                   # Probabilidade de LIVRE -> OCUPADO
PL = 0.05                   # Probabilidade de OCUPADO -> LIVRE


# ============================================================
# PRINT SEGURO (multi-thread)
# ============================================================

_print_lock = threading.Lock()

def safe_print(*args, **kwargs):
    """
    Imprime mensagens no terminal de forma segura,
    evitando sobreposição entre threads.
    """
    with _print_lock:
        print(*args, **kwargs)


# ============================================================
# FUNÇÕES AUXILIARES DE COMUNICAÇÃO TCP
# ============================================================

def enviar_linha(sock, texto):
    """
    Envia uma mensagem terminada por '\\n' através do socket.

    O protocolo usado é baseado em linhas, tal como no servidor.
    """
    sock.sendall((texto + "\n").encode("utf-8"))


def receber_linha(sock):
    """
    Recebe uma linha completa terminada por '\\n'.

    Retorna:
      - string sem o '\\n' final
      - None se a ligação for encerrada
    """
    buffer = b""

    # Ler dados até encontrar o fim da linha
    while not buffer.endswith(b"\n"):
        chunk = sock.recv(1024)

        # Ligação fechada pelo servidor
        if not chunk:
            return None

        buffer += chunk

    # Converter bytes para string UTF-8
    try:
        return buffer.decode("utf-8").rstrip("\n")
    except UnicodeDecodeError:
        return None


# ============================================================
# THREAD DE CADA LUGAR (sensor simulado)
# ============================================================

def thread_lugar(stop_event: threading.Event):
    """
    Simula o comportamento de um único lugar de estacionamento.

    Cada thread:
      - estabelece ligação TCP ao parque
      - pede um ID de lugar
      - alterna entre LIVRE e OCUPADO de forma probabilística
      - envia atualizações periódicas ao servidor
    """

    try:
        # Criar socket TCP e ligar ao servidor do parque
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.connect((PARQUE_IP, PARQUE_PORT))

        # ----------------------------------------------------
        # Pedido de ID de lugar ao parque
        # ----------------------------------------------------
        enviar_linha(s, "REQ_ID")
        resp = receber_linha(s)

        if not resp or not resp.startswith("ID_OK;;"):
            safe_print(f"[ERRO] Falha ao obter lugar ({resp})")
            return

        lugar = int(resp.split(";;", 1)[1])
        safe_print(f"[LUGAR {lugar}] Conectado ao Parque.")

        # Estado inicial do lugar
        estado = "LIVRE"

        # ----------------------------------------------------
        # Ciclo principal de simulação
        # ----------------------------------------------------
        while not stop_event.is_set():
            # Aguardar intervalo entre verificações
            time.sleep(INTERVALO)

            # Decisão probabilística de mudança de estado
            if estado == "LIVRE":
                muda = random.random() < PO
                novo = "OCUPADO" if muda else "LIVRE"
            else:
                muda = random.random() < PL
                novo = "LIVRE" if muda else "OCUPADO"

            # Enviar atualização apenas se houver mudança
            if novo != estado:
                enviar_linha(s, f"UPDATE;;{lugar};;{novo}")
                resp = receber_linha(s)

                if resp == "OK":
                    estado = novo
                    safe_print(f"[LUGAR {lugar}] Agora está {estado}.")
                else:
                    safe_print(f"[LUGAR {lugar}] Erro: {resp}")

    except Exception as e:
        # Qualquer erro inesperado durante a simulação
        safe_print(f"[LUGAR ?] Erro inesperado: {e}")

    finally:
        # ----------------------------------------------------
        # Encerramento controlado da ligação
        # ----------------------------------------------------
        try:
            enviar_linha(s, "BYE")
            _ = receber_linha(s)
        except:
            pass

        s.close()
        safe_print(
            f"[LUGAR {locals().get('lugar', '?')}] Ligação encerrada."
        )


# ============================================================
# FUNÇÃO PRINCIPAL — arranque do simulador de lugares
# ============================================================

def main():
    """
    Inicia o simulador automático de lugares.

    Responsabilidades:
      - criar as threads que simulam os lugares
      - manter o programa ativo
      - permitir encerramento controlado pelo utilizador
    """

    safe_print(
        "\n===== SIMULADOR DE LUGARES =====\n"
        f"\n[CLIENTE] A iniciar simulação com {N_LUGARES} lugares "
        f"(PO={PO}, PL={PL}, INTERVALO={INTERVALO}s)\n"
    )

    threads = []
    stop_event = threading.Event()

    # --------------------------------------------------------
    # Criação das threads (uma por lugar)
    # --------------------------------------------------------
    for _ in range(N_LUGARES):
        t = threading.Thread(
            target=thread_lugar,
            args=(stop_event,)
        )
        t.start()
        threads.append(t)

    # --------------------------------------------------------
    # Manter o simulador em execução
    # --------------------------------------------------------
    try:
        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        # Encerramento manual (CTRL+C)
        safe_print("\n[CLIENTE] Simulação encerrada pelo utilizador.\n")
        stop_event.set()

    # --------------------------------------------------------
    # Aguardar que todas as threads terminem
    # --------------------------------------------------------
    for t in threads:
        t.join()


# ============================================================
# Ponto de entrada do programa
# ============================================================

if __name__ == "__main__":
    main()

