import csv
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo
import requests

# Endpoints oficiais do sistema Bike Sampa (Tembici / Itaú) em São Paulo
BASE_GBFS = "https://saopaulo." + "publicbikesystem.net/customer/gbfs/v2/pt"
INFO_URL = f"{BASE_GBFS}/station_information.json"
STATUS_URL = f"{BASE_GBFS}/station_status.json"

# Pasta de saída (sincronizada com o 'git add data/' do seu collect.yml)
OUTPUT_DIR = "data"
FILE_USP = os.path.join(OUTPUT_DIR, "coleta_usp_interno.csv")
FILE_ENTORNO = os.path.join(OUTPUT_DIR, "coleta_metro_butanta_entorno.csv")

# Perímetro 1: Interior do Campus USP Butantã (Cidade Universitária)
USP_BOUNDS = {
    "lat_min": -23.5735,
    "lat_max": -23.5480,
    "lon_min": -46.7445,
    "lon_max": -46.7115,
}

# Perímetro 2: Entorno ampliado (cobre Metrô Butantã, Vital Brasil, Pinheiros e arredores de P1, P2, P3 e Mercadão)
ENTORNO_BOUNDS = {
    "lat_min": -23.5830,
    "lat_max": -23.5400,
    "lon_min": -46.7580,
    "lon_max": -46.7000,
}

# Estações que caem no retângulo da USP mas ficam fora do campus (do outro lado do Rio Pinheiros)
ESTACOES_FORA_DA_USP = {"262"}  # 262 - Colégio Santa Cruz

CSV_HEADERS = [
    "data_hora_sp",
    "zona",
    "station_id",
    "nome_estacao",
    "endereco",
    "lat",
    "lon",
    "capacidade",
    "bikes_disponiveis",
    "vagas_livres",
    "instalada",
    "alugando",
    "devolvendo",
]

def fetch_json(url, tentativas=3):
    for tentativa in range(1, tentativas + 1):
        try:
            response = requests.get(url, timeout=15)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            print(f"Tentativa {tentativa} falhou para {url}: {e}")
            if tentativa < tentativas:
                time.sleep(2)
    raise RuntimeError(f"Falha ao acessar {url} após {tentativas} tentativas.")

def dentro_do_perimetro(lat, lon, bounds):
    return (
        bounds["lat_min"] <= lat <= bounds["lat_max"]
        and bounds["lon_min"] <= lon <= bounds["lon_max"]
    )

def salvar_csv(caminho_arquivo, linhas):
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    arquivo_existe = os.path.isfile(caminho_arquivo)

    with open(caminho_arquivo, mode="a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_HEADERS)
        if not arquivo_existe:
            writer.writeheader()
        writer.writerows(linhas)

def main():
    agora_sp = datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%Y-%m-%d %H:%M:%S")

    info_data = fetch_json(INFO_URL)
    status_data = fetch_json(STATUS_URL)

    estacoes_info = info_data.get("data", {}).get("stations", [])
    estacoes_status = {
        s["station_id"]: s for s in status_data.get("data", {}).get("stations", [])
    }

    registros_usp = []
    registros_entorno = []

    for est in estacoes_info:
        sid = str(est.get("station_id", ""))
        lat = float(est.get("lat", 0))
        lon = float(est.get("lon", 0))

        # Ignora estações fora da macro-região USP + Entorno
        if not dentro_do_perimetro(lat, lon, ENTORNO_BOUNDS):
            continue

        st = estacoes_status.get(sid, {})
        eh_usp = dentro_do_perimetro(lat, lon, USP_BOUNDS) and (sid not in ESTACOES_FORA_DA_USP)

        linha = {
            "data_hora_sp": agora_sp,
            "zona": "USP_INTERNO" if eh_usp else "METRO_BUTANTA_ENTORNO",
            "station_id": sid,
            "nome_estacao": est.get("name", ""),
            "endereco": est.get("address", ""),
            "lat": lat,
            "lon": lon,
            "capacidade": est.get("capacity", ""),
            "bikes_disponiveis": st.get("num_bikes_available", 0),
            "vagas_livres": st.get("num_docks_available", 0),
            "instalada": st.get("is_installed", 1),
            "alugando": st.get("is_renting", 1),
            "devolvendo": st.get("is_returning", 1),
        }

        if eh_usp:
            registros_usp.append(linha)
        else:
            registros_entorno.append(linha)

    if registros_usp:
        salvar_csv(FILE_USP, registros_usp)
    if registros_entorno:
        salvar_csv(FILE_ENTORNO, registros_entorno)

    print(
        f"[{agora_sp}] Coleta concluída: "
        f"{len(registros_usp)} estações na USP | "
        f"{len(registros_entorno)} estações no entorno."
    )

if __name__ == "__main__":
    main()
