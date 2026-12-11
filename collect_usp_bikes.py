import csv
import json
import math
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo
import requests

# Centro aproximado da Cidade Universitária (USP Butantã)
USP_LAT = -23.5614
USP_LON = -46.7308
RAIO_KM = 3.5

INFO_URL = "https://publicbikesystem.net"
STATUS_URL = "https://publicbikesystem.net"

DATA_DIR = "data"
CSV_FILE = os.path.join(DATA_DIR, "usp_stations_history.csv")
META_FILE = os.path.join(DATA_DIR, "stations_metadata.json")

DIAS_SEMANA = [
    "Segunda-feira", "Terça-feira", "Quarta-feira",
    "Quinta-feira", "Sexta-feira", "Sábado", "Domingo"
]


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def fetch_json(url, tentativas=3, pausa=5):
    for i in range(tentativas):
        try:
            resp = requests.get(url, timeout=15)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            print(f"Tentativa {i + 1} falhou para {url}: {e}")
            if i < tentativas - 1:
                time.sleep(pausa)
    raise RuntimeError(f"Falha ao acessar {url} após {tentativas} tentativas.")


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    agora = datetime.now(ZoneInfo("America/Sao_Paulo"))
    timestamp_iso = agora.isoformat(timespec="seconds")
    dia_semana = DIAS_SEMANA[agora.weekday()]

    info_data = fetch_json(INFO_URL)
    status_data = fetch_json(STATUS_URL)

    estacoes_usp = {}
    for st in info_data.get("data", {}).get("stations", []):
        dist = haversine_km(USP_LAT, USP_LON, st["lat"], st["lon"])
        if dist <= RAIO_KM:
            estacoes_usp[st["station_id"]] = {
                "station_id": st["station_id"],
                "name": st.get("name", ""),
                "lat": st["lat"],
                "lon": st["lon"],
                "capacity": st.get("capacity", 0),
                "distancia_centro_usp_km": round(dist, 3),
            }

    with open(META_FILE, "w", encoding="utf-8") as f:
        json.dump(list(estacoes_usp.values()), f, ensure_ascii=False, indent=2)

    status_map = {
        st["station_id"]: st
        for st in status_data.get("data", {}).get("stations", [])
    }

    arquivo_novo = not os.path.exists(CSV_FILE)
    campos = [
        "timestamp_iso", "dia_semana", "station_id", "name",
        "lat", "lon", "capacity", "num_bikes_available",
        "num_docks_available", "is_renting", "is_returning"
    ]

    linhas_salvas = 0
    with open(CSV_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=campos)
        if arquivo_novo:
            writer.writeheader()

        for st_id, info in estacoes_usp.items():
            st_status = status_map.get(st_id)
            if not st_status:
                continue
            writer.writerow({
                "timestamp_iso": timestamp_iso,
                "dia_semana": dia_semana,
                "station_id": st_id,
                "name": info["name"],
                "lat": info["lat"],
                "lon": info["lon"],
                "capacity": info["capacity"],
                "num_bikes_available": st_status.get("num_bikes_available", 0),
                "num_docks_available": st_status.get("num_docks_available", 0),
                "is_renting": st_status.get("is_renting", 0),
                "is_returning": st_status.get("is_returning", 0),
            })
            linhas_salvas += 1

    print(f"[{timestamp_iso}] Coleta concluída: {linhas_salvas} estações salvas.")


if __name__ == "__main__":
    main()
