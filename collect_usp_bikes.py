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

# Endpoint gratuito Open-Meteo (coordenadas centrais do Campus USP Butantã)
HOST_WEATHER = "api.open-meteo." + "com"
WEATHER_URL = (
    f"https://{HOST_WEATHER}/v1/forecast"
    "?latitude=-23.5614&longitude=-46.7308"
    "&current=temperature_2m,precipitation,rain,weather_code"
    "&timezone=America%2FSao_Paulo"
)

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

DIAS_SEMANA = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sab", "Dom"]

CSV_HEADERS = [
    "data_hora_sp",
    "dia_semana",
    "eh_fim_de_semana",
    "zona",
    "station_id",
    "nome_estacao",
    "endereco",
    "lat",
    "lon",
    "capacidade",
    "bikes_disponiveis_total",
    "bikes_mecanicas",
    "bikes_eletricas",
    "bikes_quebradas",
    "vagas_livres",
    "estacao_seca",
    "estacao_cheia",
    "instalada",
    "alugando",
    "devolvendo",
    "temp_c",
    "precipitacao_mm",
    "codigo_clima_wmo",
    "esta_chovendo",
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

def obter_clima_atual():
    try:
        response = requests.get(WEATHER_URL, timeout=10)
        response.raise_for_status()
        atual = response.json().get("current", {})
        temp = atual.get("temperature_2m", "")
        precip = float(atual.get("precipitation", 0.0) or 0.0)
        rain = float(atual.get("rain", 0.0) or 0.0)
        wmo = int(atual.get("weather_code", -1) if atual.get("weather_code") is not None else -1)

        # Códigos WMO >= 51 indicam garoa, chuva, pancadas ou trovoada
        chovendo = 1 if (precip > 0 or rain > 0 or wmo >= 51) else 0
        return temp, precip, wmo, chovendo
    except Exception as e:
        print(f"Aviso: falha ao consultar clima (coleta das bikes seguirá normalmente): {e}")
        return "", "", "", ""

def dentro_do_perimetro(lat, lon, bounds):
    return (
        bounds["lat_min"] <= lat <= bounds["lat_max"]
        and bounds["lon_min"] <= lon <= bounds["lon_max"]
    )

def extrair_tipos_bike(status_estacao):
    mecanicas = 0
    eletricas = 0
    tipos = status_estacao.get("vehicle_types_available", [])
    for item in tipos:
        v_id = str(item.get("vehicle_type_id", "")).upper()
        qtd = int(item.get("count", 0))
        if "EBIKE" in v_id or "ELEC" in v_id or v_id == "2":
            eletricas += qtd
        else:
            mecanicas += qtd
    return mecanicas, eletricas

def salvar_csv(caminho_arquivo, linhas):
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    arquivo_existe = os.path.isfile(caminho_arquivo)

    with open(caminho_arquivo, mode="a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_HEADERS)
        if not arquivo_existe:
            writer.writeheader()
        writer.writerows(linhas)

def main():
    agora_dt = datetime.now(ZoneInfo("America/Sao_Paulo"))
    agora_sp = agora_dt.strftime("%Y-%m-%d %H:%M:%S")
    dia_idx = agora_dt.weekday()
    dia_semana = DIAS_SEMANA[dia_idx]
    eh_fim_de_semana = 1 if dia_idx >= 5 else 0

    info_data = fetch_json(INFO_URL)
    status_data = fetch_json(STATUS_URL)
    temp_c, precipitacao_mm, codigo_wmo, esta_chovendo = obter_clima_atual()

    estacoes_info = info_data.get("data", {}).get("stations", [])
    estacoes_status = {
        str(s["station_id"]): s for s in status_data.get("data", {}).get("stations", [])
    }

    registros_usp = []
    registros_entorno = []

    for est in estacoes_info:
        sid = str(est.get("station_id", ""))
        lat = float(est.get("lat", 0))
        lon = float(est.get("lon", 0))

        if not dentro_do_perimetro(lat, lon, ENTORNO_BOUNDS):
            continue

        st = estacoes_status.get(sid, {})
        eh_usp = dentro_do_perimetro(lat, lon, USP_BOUNDS) and (sid not in ESTACOES_FORA_DA_USP)

        total_bikes = int(st.get("num_bikes_available", 0))
        vagas = int(st.get("num_docks_available", 0))
        quebradas = int(st.get("num_bikes_disabled", 0))
        mecanicas, eletricas = extrair_tipos_bike(st)

        if (mecanicas + eletricas) == 0 and total_bikes > 0:
            mecanicas = total_bikes

        linha = {
            "data_hora_sp": agora_sp,
            "dia_semana": dia_semana,
            "eh_fim_de_semana": eh_fim_de_semana,
            "zona": "USP_INTERNO" if eh_usp else "METRO_BUTANTA_ENTORNO",
            "station_id": sid,
            "nome_estacao": est.get("name", ""),
            "endereco": est.get("address", ""),
            "lat": lat,
            "lon": lon,
            "capacidade": est.get("capacity", ""),
            "bikes_disponiveis_total": total_bikes,
            "bikes_mecanicas": mecanicas,
            "bikes_eletricas": eletricas,
            "bikes_quebradas": quebradas,
            "vagas_livres": vagas,
            "estacao_seca": 1 if total_bikes == 0 else 0,
            "estacao_cheia": 1 if vagas == 0 else 0,
            "instalada": st.get("is_installed", 1),
            "alugando": st.get("is_renting", 1),
            "devolvendo": st.get("is_returning", 1),
            "temp_c": temp_c,
            "precipitacao_mm": precipitacao_mm,
            "codigo_clima_wmo": codigo_wmo,
            "esta_chovendo": esta_chovendo,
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
        f"[{agora_sp} - {dia_semana} | {temp_c}°C | Chuva={esta_chovendo}] Coleta concluída: "
        f"{len(registros_usp)} estações na USP | "
        f"{len(registros_entorno)} estações no entorno."
    )

if __name__ == "__main__":
    main()
