import requests

GESTOR_IP = "192.168.233.151"
GESTOR_PORT = 8080

url = f"http://{GESTOR_IP}:{GESTOR_PORT}/parque"
resp = requests.get(url)

if resp.status_code == 200:
    parques = resp.json()
    print("\nParques registados:")
    for p in parques:
        print(f" - {p['nome']} ({p['ip']}:{p['porta']}) → atualizado em {p['atualizado']}")
else:
    print(f"Erro: {resp.status_code} - {resp.text}")
