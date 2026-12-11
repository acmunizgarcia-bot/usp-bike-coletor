import csv
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo
import requests

# Endpoint oficial da API Olho Vivo SPTrans (v2.1)
HOST_SPTRANS = "api.olhovivo.sptrans." + "com.br"
BASE_URL = f"http://{HOST_SPTRANS}/v2.1"

SPTRANS_TOKEN = os.environ.get("SPTRANS_TOKEN", "").strip()

# Pasta e arquivos de saída (sincronizados com 'git add data/')
OUTPUT_DIR = "data"
FILE_CIRCULARES = os.path.join(OUTPUT_DIR, "coleta_onibus_circulares_usp.csv")
FILE_PORTAO_ENTORNO = os.path.join(OUTPUT_DIR, "coleta_onibus_portoes_entorno.csv")

# Perímetro 1: Interior do Campus USP Butantã
USP_BOUNDS = {
    "lat_min": -23.5735,
    "lat_max": -23.5480,
    "lon_min": -46.7445,
    "lon_max": -46.7115,
}

# Perímetro 2: Macro-região USP + Metrô Butantã + Vital Brasil + Portões P1, P2, P3 e CPTM
ENTORNO_BOUNDS = {
    "lat_min": -23.5830,
    "lat_max": -23.5400,
    "lon_min": -46.7580,
    "lon_max": -46.7000,
}

# Grupo 1: Circulares USP (integração direta Metrô Butantã <-> Campus)
LINHAS_CIRCULARES_USP = {
    "8082",  # Metrô Butantã / Cidade Universitária (Circular 1)
    "8083",  # Metrô Butantã / Cidade Universitária (Circular 2)
    "8084",  # Metrô Butantã / Cidade Universitária (Circular 3)
    "8085",  # Metrô Butantã / Cidade Universitária (Circular 4)
    "8012",  # Metrô Butantã / Cidade Universitária (Fins de semana / Apoio)
    "8022",  # Metrô Butantã / Cidade Universitária (Fins de semana / Apoio)
}

# Grupo 2: Linhas de passagem nos portões P1, P2, P3 e Vital Brasil
LINHAS_PORTOES_ENTORNO = {
    "701U",  # Metrô Santana / Jaçanã - Cidade Universitária
    "702U",  # Terminal Amaral Gurgel - Cidade Universitária
    "715M",  # Largo da Pólvora - Jardim Maria Luiza (Corifeu / P3)
    "775A",  # Jardim Adalgisa - Metrô Vila Mariana (Corifeu / P3)
    "809R",  # Rio Pequeno - Metrô Barra Funda (Corifeu / P3)
    "8075",  # Terminal Campo Limpo - Metrô Butantã (MMDC / Vital Brasil)
    "8705",  # Terminal Casa Verde - Anhangabaú / Rio Pequeno (Vital Brasil / P2)
}

DIAS_SEMANA = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sab", "Dom"]

CSV_HEADERS = [
    "data_hora_sp",
    "dia_semana",
    "eh_fim_de_semana",
    "grupo_linha",
    "letreiro_completo",
    "codigo_linha_cl",
    "sentido_sl",
    "terminal_origem",
    "terminal_destino",
    "qtd_veiculos_linha_total",
    "qtd_veiculos_na_regiao",
    "qtd_veiculos_dentro_usp",
    "prefixo_veiculo",
    "acessivel",
    "lat",
    "lon",
    "localizacao_atual",
    "hora_gps_utc",
]

def dentro_do_perimetro(lat, lon, bounds):
    return (
        bounds["lat_min"] <= lat <= bounds["lat_max"]
        and bounds["lon_min"] <= lon <= bounds["lon_max"]
    )

def autenticar_sptrans(session):
    if not SPTRANS_TOKEN:
        raise RuntimeError("Variável SPTRANS_TOKEN não encontrada nos Secrets do GitHub.")
    url_auth = f"{BASE_URL}/Login/Autenticar?token={SPTRANS_TOKEN}"
    resp = session.post(url_auth, timeout=15)
    resp.raise_for_status()
    if resp.text.strip().lower() != "true":
        raise RuntimeError(f"Falha na autenticação SPTrans: {resp.text}")

def buscar_linhas(session, termo):
    url = f"{BASE_URL}/Linha/Buscar?termosBusca={termo}"
    resp = session.get(url, timeout=15)
    resp.raise_for_status()
    return resp.json()

def obter_posicoes_linha(session, codigo_linha_cl):
    url = f"{BASE_URL}/Posicao/Linha?codigoLinha={codigo_linha_cl}"
    resp = session.get(url, timeout=15)
    resp.raise_for_status()
    return resp.json()

def salvar_csv(caminho_arquivo, linhas):
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    arquivo_existe = os.path.isfile(caminho_arquivo)

    with open(caminho_arquivo, mode="a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_HEADERS)
        if not arquivo_existe:
            writer.writeheader()
        writer.writerows(linhas)

def processar_grupo(session, lista_base, nome_grupo, agora_sp, dia_semana, eh_fim_de_semana):
    registros = []
    linhas_processadas = set()

    for termo in sorted(lista_base):
        try:
            encontradas = buscar_linhas(session, termo)
            time.sleep(0.3)
        except Exception as e:
            print(f"Aviso ao buscar linha {termo}: {e}")
            continue

        for info in encontradas:
            cl = info.get("cl")
            lt = str(info.get("lt", "")).strip()
            tl = str(info.get("tl", "")).strip()
            sl = info.get("sl")

            # Garante que só pegamos a linha exata (ex: 8082) e não variações não solicitadas
            if lt != termo or cl in linhas_processadas:
                continue
            linhas_processadas.add(cl)

            letreiro = f"{lt}-{tl}"
            tp = info.get("tp", "")
            ts = info.get("ts", "")

            try:
                pos_data = obter_posicoes_linha(session, cl)
                time.sleep(0.3)
            except Exception as e:
                print(f"Aviso ao buscar posições da linha {letreiro} (cl={cl}): {e}")
                continue

            veiculos = pos_data.get("vs", [])
            qtd_total = len(veiculos)

            # Conta quantos veículos da linha estão na macro-região USP/Butantã e quantos estão dentro do campus
            na_regiao = []
            dentro_usp_count = 0
            for v in veiculos:
                lat = float(v.get("py", 0))
                lon = float(v.get("px", 0))
                if dentro_do_perimetro(lat, lon, ENTORNO_BOUNDS):
                    eh_usp = dentro_do_perimetro(lat, lon, USP_BOUNDS)
                    if eh_usp:
                        dentro_usp_count += 1
                    na_regiao.append((v, lat, lon, eh_usp))

            # Se não houver nenhum carro na região naquele instante, grava 1 linha resumo com qtd=0
            # (importante para medir "buracos" sem ônibus perto dos portões)
            if not na_regiao:
                registros.append({
                    "data_hora_sp": agora_sp,
                    "dia_semana": dia_semana,
                    "eh_fim_de_semana": eh_fim_de_semana,
                    "grupo_linha": nome_grupo,
                    "letreiro_completo": letreiro,
                    "codigo_linha_cl": cl,
                    "sentido_sl": sl,
                    "terminal_origem": tp,
                    "terminal_destino": ts,
                    "qtd_veiculos_linha_total": qtd_total,
                    "qtd_veiculos_na_regiao": 0,
                    "qtd_veiculos_dentro_usp": 0,
                    "prefixo_veiculo": "",
                    "acessivel": "",
                    "lat": "",
                    "lon": "",
                    "localizacao_atual": "SEM_VEICULO_NA_REGIAO",
                    "hora_gps_utc": "",
                })
            else:
                for v, lat, lon, eh_usp in na_regiao:
                    registros.append({
                        "data_hora_sp": agora_sp,
                        "dia_semana": dia_semana,
                        "eh_fim_de_semana": eh_fim_de_semana,
                        "grupo_linha": nome_grupo,
                        "letreiro_completo": letreiro,
                        "codigo_linha_cl": cl,
                        "sentido_sl": sl,
                        "terminal_origem": tp,
                        "terminal_destino": ts,
                        "qtd_veiculos_linha_total": qtd_total,
                        "qtd_veiculos_na_regiao": len(na_regiao),
                        "qtd_veiculos_dentro_usp": dentro_usp_count,
                        "prefixo_veiculo": v.get("p", ""),
                        "acessivel": 1 if v.get("a") else 0,
                        "lat": lat,
                        "lon": lon,
                        "localizacao_atual": "DENTRO_USP" if eh_usp else "ENTORNO_PORTOES_METRO",
                        "hora_gps_utc": v.get("ta", ""),
                    })

    return registros

def main():
    agora_dt = datetime.now(ZoneInfo("America/Sao_Paulo"))
    agora_sp = agora_dt.strftime("%Y-%m-%d %H:%M:%S")
    dia_idx = agora_dt.weekday()
    dia_semana = DIAS_SEMANA[dia_idx]
    eh_fim_de_semana = 1 if dia_idx >= 5 else 0

    session = requests.Session()
    autenticar_sptrans(session)

    reg_circulares = processar_grupo(
        session, LINHAS_CIRCULARES_USP, "CIRCULAR_USP", agora_sp, dia_semana, eh_fim_de_semana
    )
    reg_portoes = processar_grupo(
        session, LINHAS_PORTOES_ENTORNO, "PORTOES_ENTORNO", agora_sp, dia_semana, eh_fim_de_semana
    )

    if reg_circulares:
        salvar_csv(FILE_CIRCULARES, reg_circulares)
    if reg_portoes:
        salvar_csv(FILE_PORTAO_ENTORNO, reg_portoes)

    print(
        f"[{agora_sp} - {dia_semana}] Coleta SPTrans concluída: "
        f"{len(reg_circulares)} registros circulares USP | "
        f"{len(reg_portoes)} registros linhas dos portões."
    )

if __name__ == "__main__":
    main()
