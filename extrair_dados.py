# UNIVERSIDADE FEDERAL DO PARANÁ - CAMPUS PONTAL DO PARANÁ - CENTRO DE ESTUDOS DO MAR
# APLICATIVO WEB DESENVOLVIDO COMO PARTE DO TRABALHO DE CONCLUSÃO DE CURSO PARA OBTENÇÃO DO TÍTULO DE BACHAREL EM ENGENHARIA AMBIENTAL E SANITÁRIA
# DISCENTE: VINÍCIUS ROBERTO GIEBELUKA
# ORIENTADOR: EDUARDO DE PAULA KIRINUS


# Bibliotecas utilizadas
import os #interagir com o sistema operacional 
import sys #interagir com o sistema operacional 
import json #gerar arquivos de texto json
import requests #fazer requisições para a API open-meteo
import pandas as pd #manipular de dados
import numpy as np #operações numéricas
import matplotlib.pyplot as plt #gerar de gráficos
import matplotlib.dates as mdates #formatação de datas nos gráficos
from selafin_io_pp import ppSELAFIN #ler arquivos selafin (.slf) 

# CONFIGURAÇÕES do arquivo .slf
LATITUDE = -25.52 #coordenadas para importar os dados de forecast/histórico
LONGITUDE = -48.52 #coordenadas para importar os dados de forecast/histórico

NODO_DE_ANALISE = 21544  # O nó específico para analisar

# FUNÇÃO DE EXTRAÇÃO DE DADOS
def extrair_dados_simulacao(slf_path):    
    print(f"Extraindo dados da simulação (.slf) para o nó: {NODO_DE_ANALISE}...") 
    try:
        slf = ppSELAFIN(slf_path) #leitor da biblioteca selafin
        slf.readHeader() #Lê o cabeçalho das colunas do arquivo
        slf.readTimes() #Lê os todos os passos de tempo arquivo (para o nó de analise)

        tempos = slf.getTimes() #pega os tempos do arquivo e salva nessa variável
        nomes_variaveis = [name.strip().replace('\x00', '') for name in slf.getVarNames()] #limpa os nomes das variáveis (espaços vazios e caracteres nulos)

        slf.readVariablesAtNode(NODO_DE_ANALISE - 1) # corrige o numero do nó, SELAFIN é base 1, Python é base 0
        node_data = slf.getVarValuesAtNode() #método que pega os valores das variáveis
        slf.close() #fecha o arquivo .slf após a leitura

        df = pd.DataFrame(node_data, index=tempos, columns=nomes_variaveis) #cria um DataFrame pandas (tabela) com os dados lidos

        def calculate_mag_dir(df_in, u_col_substr, v_col_substr, prefix): #Função que calcula intensidade do vento/corrente
            try:
                u_col = next(col for col in df_in.columns if u_col_substr in col) #Encontra o nome completo da coluna 
                v_col = next(col for col in df_in.columns if v_col_substr in col)
                u, v = df_in[u_col], df_in[v_col] #declara as variaveis u e v (componentes do vento e corrente)

                df_in[f'{prefix}_intensity'] = np.sqrt(u**2 + v**2) #calcula a intensidade
                rads = np.arctan2(u, v) #calcula a direção em radianos
                degs = np.rad2deg(rads) #converte para graus
                df_in[f'{prefix}_direction'] = (degs + 360) % 360 #ajusta para 0-360 graus
                print(f"-> Variáveis de direção e intensidade para '{prefix}' calculadas.")
            except StopIteration:
                print(f"-> Aviso: Componentes U/V para '{prefix}' não encontrados. Cálculo ignorado.") #mensagem em caso de erro

        calculate_mag_dir(df, 'VELOCITY U', 'VELOCITY V', 'current')  # Chama a função auxiliar para correntes
        calculate_mag_dir(df, 'WIND ALONG X', 'WIND ALONG Y', 'wind')  # Chama a função auxiliar para o vento

        resultados = {} # Cria um dicionário vazio para salvar os resultados
        resultados['series_temporais'] = df.to_dict(orient='list') # Salva os resultados no dicionário

        # Calcula e salva os vetores médios (U e V)
        resultados['vetores_medios'] = {}
        try:
            # Pega a coluna exata de Vento X (U) e Vento Y (V)
            vento_u_col = next(col for col in df.columns if 'WIND ALONG X' in col)
            vento_v_col = next(col for col in df.columns if 'WIND ALONG Y' in col)
            resultados['vetores_medios']['vento_u_medio'] = df[vento_u_col].mean()
            resultados['vetores_medios']['vento_v_medio'] = df[vento_v_col].mean()
        except (StopIteration, KeyError):
            print("-> Aviso: Colunas de Vento (WIND ALONG X/Y) não encontradas para vetores_medios.")
        try:
            # Pega a coluna exata de Corrente U e Corrente V
            corr_u_col = next(col for col in df.columns if 'VELOCITY U' in col)
            corr_v_col = next(col for col in df.columns if 'VELOCITY V' in col)
            resultados['vetores_medios']['corrente_u_media'] = df[corr_u_col].mean()
            resultados['vetores_medios']['corrente_v_media'] = df[corr_v_col].mean()
        except (StopIteration, KeyError):
             print("-> Aviso: Coluns de Corrente (VELOCITY U/V) não encontradas para vetores_medios.")
        
        # calcula estatísticas (média, máxima, minima) para as variáveis DO MODELO
        
        resultados['estatisticas'] = {}
        for var, series in resultados['series_temporais'].items():
            if series and any(np.nan_to_num(series)):
                series_np = np.array(series)
                min_val, max_val, mean_val = np.min(series_np), np.max(series_np), np.mean(series_np)

                 # Adiciona unidades do SI
                unit = ""
                if 'intensity' in var or 'VELOCITY' in var or 'WIND' in var:
                    unit = " m/s"
                elif 'SURFACE' in var:
                    unit = " m"
                
                 # Formata a string de estatísticas
                resultados['estatisticas'][var] = f"Mín: {min_val:.2f}{unit}, Máx: {max_val:.2f}{unit}, Méd: {mean_val:.2f}{unit}"
            else:
                resultados['estatisticas'][var] = "Dados indisponíveis ou zerados."

        return resultados

    except Exception as e: #captura erros 
        print(f"ERRO ao ler arquivo de simulação: {e}")
        return {'series_temporais': {}, 'estatisticas': {}, 'vetores_medios': {}}

# FUNÇÕES DA API (open-meteo)
def extrair_dados_api(sim_date_str):
    print("Extraindo dados da API (Histórico e Previsão)...")
    try:
        # Define quantos dias de histórico/previsão buscar
        # Histórico: Começa 3 dias *antes* da data da simulação
        start_date_hist = (pd.to_datetime(sim_date_str) - pd.Timedelta(days=3)).strftime('%Y-%m-%d')
        # Histórico: Termina 1 dia *antes* da data da simulação
        end_date_hist = (pd.to_datetime(sim_date_str) - pd.Timedelta(days=1)).strftime('%Y-%m-%d')
        
        # Previsão: Começa hoje
        start_date_fore = pd.Timestamp.now().strftime('%Y-%m-%d')
        # Previsão: Termina 3 dias depois de hoje
        end_date_fore = (pd.Timestamp.now() + pd.Timedelta(days=3)).strftime('%Y-%m-%d')
        
        # Chamadas de API utilizando biblioteca requests
        # Dados de histórico meteorológico
        params_meteo_hist = {"latitude": LATITUDE, "longitude": LONGITUDE, "start_date": start_date_hist, "end_date": end_date_hist, "hourly": "temperature_2m,relativehumidity_2m,surface_pressure,windspeed_10m,winddirection_10m"}
        response_meteo_hist = requests.get("https://archive-api.open-meteo.com/v1/archive", params=params_meteo_hist)
        df_meteo_hist = pd.DataFrame(response_meteo_hist.json()['hourly']) # Converte o JSON em tabela

        # Dados de histórico de ondas
        params_wave_hist = {"latitude": LATITUDE, "longitude": LONGITUDE, "start_date": start_date_hist, "end_date": end_date_hist, "hourly": "wave_height"}
        response_wave_hist = requests.get("https://marine-api.open-meteo.com/v1/marine", params=params_wave_hist)
        df_wave_hist = pd.DataFrame(response_wave_hist.json()['hourly'])

        # Dados de previsão meteorológica
        params_meteo_fore = {"latitude": LATITUDE, "longitude": LONGITUDE, "start_date": start_date_fore, "end_date": end_date_fore, "hourly": "temperature_2m,relativehumidity_2m,surface_pressure,windspeed_10m,winddirection_10m"}
        response_meteo_fore = requests.get("https://api.open-meteo.com/v1/forecast", params=params_meteo_fore)
        df_meteo_fore = pd.DataFrame(response_meteo_fore.json()['hourly'])

        # Dados de previsão de ondas
        params_wave_fore = {"latitude": LATITUDE, "longitude": LONGITUDE, "start_date": start_date_fore, "end_date": end_date_fore, "hourly": "wave_height"}
        response_wave_fore = requests.get("https://marine-api.open-meteo.com/v1/marine", params=params_wave_fore)
        df_wave_fore = pd.DataFrame(response_wave_fore.json()['hourly'])

        # Junta os dados metereológicos e ondas em uma única tabela
        df_hist = pd.merge(df_meteo_hist, df_wave_hist, on='time')
        df_fore = pd.merge(df_meteo_fore, df_wave_fore, on='time')
        
        # Retorna os dados
        return {"historico": df_hist.to_dict(), "previsao": df_fore.to_dict()}
    
    except Exception as e:
        print(f"ERRO ao buscar dados da API: {e}")
        return {} # Retorna dicionário vazio se a API falhar


# FUNÇÃO DE GERAÇÃO DO SUMÁRIO EXECUTIVO 
def gerar_sumario_executivo(df_previsao, dados_simulacao):
    
    # Dicionário básico do ISL das regiões da baía de Paranaguá
    mapa_geografia_isl = {
        "norte": ("Baía de Guaraqueçaba", 10, "Manguezal" ),
        "nordeste": ("Baía de Guaraqueçaba", 10, "Manguezal" ),
        "noroeste": ("Baía de Antonina", 10, "Manguezal" ),
        "oeste": ("Baía de Antonina / Paranaguá", 10, "Manguezal"),
        "sudoeste": ("Região Portuária de Paranaguá", 8, "Estruturas artificiais abrigadas"),
        "sul": ("Região Portuária de Paranaguá", 8, "Estruturas artificiais abrigadas"),
        "sudeste": ("Pontal do Sul", 9, "Planícies de maré e manguezais"),
        "leste": ("Ilha do Mel", 3, "Praia dissipativa de areia fina" ),
        "variadas": ("Múltiplas áreas", 0, "Sensibilidade variada") # Caso de fallback
    }

    # PARTE 1: ANÁLISE DA PREVISÃO (API)

    if df_previsao.empty: # Verifica erros (dataframe vazio)
        resumo_metocean = "Dados de previsão não puderam ser carregados."
        comportamento_mancha = "A análise de comportamento da mancha não pôde ser realizada."
    else:
        velocidade_media_vento = df_previsao['windspeed_10m'].mean() # Calcula a média da velocidade do vento nos próximos 3 dias
        pico_vento = df_previsao['windspeed_10m'].max()
        def get_quadrante(d): # Função interna para converter a direção (graus) em texto
            if 337.5 <= d <= 360 or 0 <= d < 22.5: return "Norte"
            if 22.5 <= d < 67.5: return "Nordeste"
            if 67.5 <= d < 112.5: return "Leste"
            if 112.5 <= d < 157.5: return "Sudeste"
            if 157.5 <= d < 202.5: return "Sul"
            if 202.5 <= d < 247.5: return "Sudoeste"
            if 247.5 <= d < 292.5: return "Oeste"
            if 292.5 <= d < 337.5: return "Noroeste"
            return "Variável"
        df_previsao['quadrante_vento'] = df_previsao['winddirection_10m'].apply(get_quadrante)
        direcao_predominante = df_previsao['quadrante_vento'].mode()[0]
        # Monta o parágrafo com as informações da API
        resumo_metocean = (f"A previsão meteorológica (via API Open-Meteo) para os próximos dias na região indica ventos predominantes da direção {direcao_predominante}, com velocidade média esperada de {velocidade_media_vento:.2f} m/s. A temperatura do ar prevista é de {df_previsao['temperature_2m'].mean():.1f}°C, e a altura de onda é {df_previsao['wave_height'].mean():.2f} m.")
        
        mapa_direcao = {"Norte": "sul", "Nordeste": "sudoeste", "Leste": "oeste", "Sudeste": "noroeste", "Sul": "norte", "Sudoeste": "nordeste", "Oeste": "leste", "Noroeste": "sudeste"}
        direcao_transporte_api = mapa_direcao.get(direcao_predominante, "variadas") # Calcula a direção de transporte (o contrário de onde vem o vento)
        
        # Previsão do comportamento da mancha baseada na intensidade do vento
        comportamento_mancha = "Com base nas condições de vento previstas, a trajetória da mancha de óleo seria "
        if velocidade_media_vento < 5: comportamento_mancha += "pouco alterada "
        elif 5 <= velocidade_media_vento < 10: comportamento_mancha += "alterada moderadamente "
        else: comportamento_mancha += "alterada significativamente "
        comportamento_mancha += f"para a direção {direcao_transporte_api}, impulsionado pelos ventos de {direcao_predominante}."

    # PARTE 2: ANÁLISE DA SIMULAÇÃO (TELEMAC)
    paragrafo_simulacao = ""
    direcao_transporte_simulacao = "indeterminada" # Valor padrão
    
    try:
        # Pega estatísticas de intensidade 
        stats_vento = dados_simulacao.get('estatisticas', {}).get('wind_intensity')
        stats_corrente = dados_simulacao.get('estatisticas', {}).get('current_intensity')
        
        # Estatisticas dos dados do modelo   
        if stats_vento and stats_corrente and 'Méd: ' in stats_vento and 'Méd: ' in stats_corrente:
            media_vento = float(stats_vento.split('Méd: ')[1].split(' ')[0])
            media_corrente = float(stats_corrente.split('Méd: ')[1].split(' ')[0])
            paragrafo_simulacao = f"A análise foi executada considerando as variáveis da simulação, resultando em uma intensidade de vento média de {media_vento:.2f} m/s e correntes com média de {media_corrente:.2f} m/s no ponto de análise."
        else:
            paragrafo_simulacao = "As estatísticas detalhadas das condições de vento e corrente da simulação não puderam ser geradas." #para caso de erro
        
        # Realiza um cálculo vetorial (direção da corrente + 3% direção do vento) para determinar a direção de transporte da mancha
        
        # Busca os vetores do vento
        vetores_medios = dados_simulacao.get('vetores_medios', {})
        vento_u = vetores_medios.get('vento_u_medio') 
        vento_v = vetores_medios.get('vento_v_medio')
        # Busca também os vetores da corrente
        corrente_u = vetores_medios.get('corrente_u_media')
        corrente_v = vetores_medios.get('corrente_v_media')

        # Fator de deriva do vento (padrão de 3%)
        FATOR_DERIVA_VENTO = 0.03

        # Checa se todos os vetores existem
        if vento_u is not None and vento_v is not None and corrente_u is not None and corrente_v is not None:
            
            # Soma vetorial: Vetor Mancha = 1.0 * Vetor Corrente + 0.03 * Vetor Vento
            transporte_u = corrente_u + (vento_u * FATOR_DERIVA_VENTO)
            transporte_v = corrente_v + (vento_v * FATOR_DERIVA_VENTO)
            
            # Calcula o ângulo do vetor resultante
            rads = np.arctan2(transporte_v, transporte_u) 
            degs_transporte = (np.rad2deg(rads) + 360) % 360 
            
            # Converter ângulo de transporte  em quadrante
            def get_transporte_quadrante(d):
                if 337.5 <= d or d < 22.5: return "leste" # 0
                if 22.5 <= d < 67.5: return "nordeste"
                if 67.5 <= d < 112.5: return "norte" # 90
                if 112.5 <= d < 157.5: return "noroeste"
                if 157.5 <= d < 202.5: return "oeste" # 180
                if 202.5 <= d < 247.5: return "sudoeste"
                if 247.5 <= d < 292.5: return "sul" # 270
                if 292.5 <= d < 337.5: return "sudeste"
                return "variada"
            
            direcao_transporte_simulacao = get_transporte_quadrante(degs_transporte)
            
            # Atualiza o parágrafo com a informação sobre a direção de transporte
            paragrafo_simulacao += f" O transporte resultante calculado para o cenário foi para {direcao_transporte_simulacao.upper()}."
        else:
            paragrafo_simulacao += " A direção de transporte da simulação não pôde ser calculada (dados de vetor U/V ausentes)."
            

    except (IndexError, TypeError, ValueError, KeyError) as e: #em caso de exceção ou erros
        print(f"AVISO: Não foi possível gerar o parágrafo de resumo da simulação. Erro: {e}")
        paragrafo_simulacao = "As estatísticas detalhadas das condições de vento e corrente da simulação não puderam ser geradas."

    # PARTE 3: ANÁLISE ISL 
    
    # Busca as informações geográficas do dicionario baseado na direção de transporte
    local, isl, desc_isl = mapa_geografia_isl.get(direcao_transporte_simulacao, ("Área desconhecida", 0, "N/A"))
    
    if isl == 0:
         paragrafo_isl = f"A direção de transporte da simulação ({direcao_transporte_simulacao}) não pôde ser determinada ou aponta para múltiplas áreas."
    elif isl >= 9: # Risco alto
        paragrafo_isl = f"O eixo de transporte {direcao_transporte_simulacao.upper()} indica possível risco de impacto direto na região de {local}. Esta área possui a classificação de sensibilidade ISL {isl} ({desc_isl})"
    elif isl >= 5: # Risco médio
        paragrafo_isl = f"O eixo de transporte {direcao_transporte_simulacao.upper()} indica possível risco de impacto para a região de {local}. A área é classificada com ISL {isl} ({desc_isl})."
    else: # Baixo risco
        paragrafo_isl = f"O eixo de transporte {direcao_transporte_simulacao.upper()} indica possível impacto na {local}. A área é classificada com ISL {isl} ({desc_isl})."

    # Retorna os parágrafos que compõem o sumário executivo
    return resumo_metocean, comportamento_mancha, paragrafo_isl, paragrafo_simulacao

# FUNÇÕES PARA GERAR GRÁFICOS
# GRÁFICOS API
def gerar_graficos_api(df, sufixo, graficos_path):
    print(f"Gerando gráficos para: {sufixo}")
    
    # Configuração para gráficos de temperatura e ondas (Linha)
    
    variaveis = {
        "temperatura": {"label": "Temperatura", "unit": "°C", "col": "temperature_2m", "color": "#FF7F50"},
        "ondas": {"label": "Altura de Onda", "unit": "m", "col": "wave_height", "color": "#4682B4"},
    }
    caminhos_graficos = {}

    # Gráfico de Vento (Quiver) 
    try:
        nome_arquivo_vento = f'grafico_vento_{sufixo}.png'
        caminho_completo_vento = os.path.join(graficos_path, nome_arquivo_vento)
        
        if not df.empty and 'windspeed_10m' in df.columns and 'winddirection_10m' in df.columns:
            fig, ax = plt.subplots(figsize=(6, 4)) # Tamanho 
            
            # Preparar dados
            timestamps = pd.to_datetime(df['time'])
            intensity = df['windspeed_10m']
            direction_meteo = df['winddirection_10m'] # Direção DE ONDE VEM (0=N, 90=E)

            # Converter direção meteorológica (de onde vem) para vetores U e V (para onde vai)
           
            rads_para_vetor = np.deg2rad(direction_meteo)
            u_norm = -np.sin(rads_para_vetor)
            v_norm = -np.cos(rads_para_vetor)

            # Plotar a linha de intensidade
            ax.plot(timestamps, intensity, color='#B22222', alpha=0.7, linestyle='--')
            
            # Plotar as setas sobre a linha
            # Amostrar os dados para não poluir o gráfico (ex: a cada 6 horas)
            step = 6
            ax.quiver(timestamps[::step], intensity[::step], u_norm[::step], v_norm[::step], 
                      color='#B22222', pivot='middle', 
                      scale_units='width', scale=15, # Ajuste a escala conforme necessário
                      headwidth=3, headlength=4)
            
            # Calcular estatísticas
            min_val, max_val, mean_val = intensity.min(), intensity.max(), intensity.mean()
            stats_text = f"Mín: {min_val:.2f} m/s | Méd: {mean_val:.2f} m/s | Máx: {max_val:.2f} m/s"
            
            # Configura os títulos e os eixos
            ax.set_title(f'Vento (Intensidade e Direção) - {sufixo.capitalize()}\n{stats_text}', fontsize=14)
            ax.set_xlabel('Data', fontsize=12)
            ax.set_ylabel('Intensidade (m/s)', fontsize=12)
            
            # Formatação da data no eixo X (Dia/Mes)
            myFmt = mdates.DateFormatter('%d/%m')
            ax.xaxis.set_major_formatter(myFmt)
            ax.tick_params(axis='x', which='major', labelsize=10, rotation=0)
            
            ax.grid(True) # Grade do gráfico
            fig.tight_layout() # Ajusta o padding (espaço em torno do gráfico)
            fig.savefig(caminho_completo_vento) # Salva o gráfico
            plt.close(fig)
            caminhos_graficos['vento'] = os.path.join('graficos_gerados', nome_arquivo_vento)
            print(f"-> Gráfico de vento (quiver) para '{sufixo}' gerado.")
            
    except Exception as e: # Para o caso de erros de leitura
        print(f"AVISO: Não foi possível gerar o gráfico de vetores de vento da API. Erro: {e}")

    # --- 2. Gráficos de Linha (Temperatura, Ondas) ---
    for nome, p in variaveis.items():
        nome_arquivo = f'grafico_{nome}_{sufixo}.png'
        caminho_completo = os.path.join(graficos_path, nome_arquivo)
        if not df.empty and p['col'] in df.columns:
            try:
                fig, ax = plt.subplots(figsize=(6, 4)) # Ajuste do tamanho
                dados_serie = df[p['col']]
                ax.plot(pd.to_datetime(df['time']), dados_serie, linewidth=2, color=p['color']) # Configuração da linha
                min_val, max_val, mean_val = dados_serie.min(), dados_serie.max(), dados_serie.mean()
                stats_text = f"Mín: {min_val:.2f} {p['unit']} | Méd: {mean_val:.2f} {p['unit']} | Máx: {max_val:.2f} {p['unit']}" # Estatisticas das variaveis
                ax.set_title(f'{p["label"]} - {sufixo.capitalize()}\n{stats_text}', fontsize=14) # Título do gráfico
                
                ax.set_xlabel("Data", fontsize=12) # Eixo X
                ax.set_ylabel(f'{p["label"]} ({p["unit"]})', fontsize=12) # Eixo Y
                
                myFmt = mdates.DateFormatter('%d/%m') # Formatação da data no eixo X (Dia/Mes)
                ax.xaxis.set_major_formatter(myFmt)
                ax.tick_params(axis='x', which='major', labelsize=10, rotation=0) # Eixo X
                ax.grid(True)
                fig.tight_layout()
                fig.savefig(caminho_completo) # Salva o gráfico
                plt.close(fig)
                caminhos_graficos[nome] = os.path.join('graficos_gerados', nome_arquivo)
                print(f"-> Gráfico de linha '{nome}' para '{sufixo}' gerado.")
            except Exception as e:
                print(f"AVISO: Não foi possível gerar o gráfico de linha '{nome}'. Erro: {e}")
                
    return caminhos_graficos

# GERA GRÁFICOS SIMULAÇÃO (MODELO telemac ECOS)
def gerar_graficos_simulacao(dados, graficos_path, sim_date_str):
    print("Gerando gráficos para: simulação")
    caminhos_graficos = {}

    # CONTROLE DE PASSOS DE TEMPO
    INDICE_INICIAL = 1 
    
    NUM_PASSOS_PARA_MOSTRAR = 8 # Mude para None (sem aspas) se quiser ver TODOS os passos

    if NUM_PASSOS_PARA_MOSTRAR is None:
        INDICE_FINAL = None # Vai até o fim da lista
    else:
        INDICE_FINAL = INDICE_INICIAL + NUM_PASSOS_PARA_MOSTRAR

    # GRÁFICO DO VENTO (INTENSIDADE + DIREÇÃO)
    try:
        u_wind_series = dados['series_temporais'].get('WIND ALONG X')
        v_wind_series = dados['series_temporais'].get('WIND ALONG Y')
        intensity_wind_series = dados['series_temporais'].get('wind_intensity')

        if u_wind_series and v_wind_series and intensity_wind_series:
            fig, ax = plt.subplots(figsize=(6, 4)) 
            
            # Pega os dados de tempo (em segundos) e converte para data/hora
            timestamps = pd.to_datetime(pd.date_range(start=sim_date_str, periods=len(u_wind_series), freq='h'))
            u_wind = np.array(u_wind_series)
            v_wind = np.array(v_wind_series)
            intensity_wind = np.array(intensity_wind_series)
            
            # APLICA O CONTROLE DE PASSOS DE TEMPO
            timestamps_filt = timestamps[INDICE_INICIAL:INDICE_FINAL]
            u_wind_filt = u_wind[INDICE_INICIAL:INDICE_FINAL]
            v_wind_filt = v_wind[INDICE_INICIAL:INDICE_FINAL]
            intensity_wind_filt = intensity_wind[INDICE_INICIAL:INDICE_FINAL]
        

            ax.plot(timestamps_filt, intensity_wind_filt, color='#B22222', alpha=0.7, linestyle='--') # Linha de intensidade

            # Normaliza os vetores de direção
            magnitudes = np.sqrt(u_wind_filt**2 + v_wind_filt**2)
            u_norm = np.divide(u_wind_filt, magnitudes, out=np.zeros_like(u_wind_filt), where=magnitudes!=0)
            v_norm = np.divide(v_wind_filt, magnitudes, out=np.zeros_like(v_wind_filt), where=magnitudes!=0)
            
            # Desenha as setas sobre a linha
            ax.quiver(timestamps_filt, intensity_wind_filt, u_norm, v_norm, 
                      color='#B22222', pivot='middle', 
                      scale_units='width', scale=10, #tamanho das setas
                      headwidth=3, headlength=4)

            # Configura títulos e eixos
            titulo = 'Vento (Intensidade e Direção)'
            stats_text = dados['estatisticas'].get('wind_intensity', '') 
            ax.set_title(f'{titulo}\n{stats_text}', fontsize=14)
            ax.set_xlabel('Hora', fontsize=12)
            ax.set_ylabel('Intensidade (m/s)', fontsize=12)

            # Formata o eixo X para mostrar apenas a hora
            myFmt = mdates.DateFormatter('%Hh')
            ax.xaxis.set_major_formatter(myFmt)
            
            ax.grid(True) # Grade do gráfico
            fig.tight_layout()
            nome_arquivo = 'grafico_sim_wind_vector.png' # Nome do arquivo
            caminho_completo = os.path.join(graficos_path, nome_arquivo)
            fig.savefig(caminho_completo)
            plt.close(fig)
            caminhos_graficos['wind_intensity'] = os.path.join('graficos_gerados', nome_arquivo)
    except Exception as e: # Em caso de erro
        print(f"AVISO: Não foi possível gerar o gráfico de vetores de vento. Erro: {e}")

    # GRÁFICO CORRENTE, segue a mesma lógica do gráfico de vento
    try:
        u_current_series = dados['series_temporais'].get('VELOCITY U')
        v_current_series = dados['series_temporais'].get('VELOCITY V')
        intensity_current_series = dados['series_temporais'].get('current_intensity')

        if u_current_series and v_current_series and intensity_current_series:
            fig, ax = plt.subplots(figsize=(6, 4))
            
            timestamps = pd.to_datetime(pd.date_range(start=sim_date_str, periods=len(u_current_series), freq='h'))
            u_current = np.array(u_current_series)
            v_current = np.array(v_current_series)
            intensity_current = np.array(intensity_current_series)
            
      
            timestamps_filt = timestamps[INDICE_INICIAL:INDICE_FINAL]
            u_current_filt = u_current[INDICE_INICIAL:INDICE_FINAL]
            v_current_filt = v_current[INDICE_INICIAL:INDICE_FINAL]
            intensity_current_filt = intensity_current[INDICE_INICIAL:INDICE_FINAL]
         
            
            ax.plot(timestamps_filt, intensity_current_filt, color='#228B22', alpha=0.7, linestyle='--')
            
            magnitudes_current = np.sqrt(u_current_filt**2 + v_current_filt**2)
            u_norm_current = np.divide(u_current_filt, magnitudes_current, out=np.zeros_like(u_current_filt), where=magnitudes_current!=0)
            v_norm_current = np.divide(v_current_filt, magnitudes_current, out=np.zeros_like(v_current_filt), where=magnitudes_current!=0)

            ax.quiver(timestamps_filt, intensity_current_filt, u_norm_current, v_norm_current,
                      color='#228B22', pivot='middle', 
                      scale_units='width', scale=10, #tamanho das setas
                      headwidth=3, headlength=4)
            
            titulo = 'Corrente (Intensidade e Direção)'
            stats_text = dados['estatisticas'].get('current_intensity', '')
            ax.set_title(f'{titulo}\n{stats_text}', fontsize=14)
            ax.set_xlabel('Hora', fontsize=12)
            ax.set_ylabel('Intensidade (m/s)', fontsize=12)

            myFmt = mdates.DateFormatter('%Hh')
            ax.xaxis.set_major_formatter(myFmt)
            
            ax.grid(True)
            fig.tight_layout()
            nome_arquivo = 'grafico_sim_current_vector.png'
            caminho_completo = os.path.join(graficos_path, nome_arquivo)
            fig.savefig(caminho_completo)
            plt.close(fig)
            caminhos_graficos['current_intensity'] = os.path.join('graficos_gerados', nome_arquivo)
    except Exception as e:
        print(f"Não foi possível gerar o gráfico de vetores de corrente. Erro: {e}")

    # GRÁFICO DO NÍVEL DO MAR (Linha)
    try:
        serie_temporal = dados['series_temporais'].get('FREE SURFACE')
        if serie_temporal and any(np.nan_to_num(serie_temporal)):
            fig, ax = plt.subplots(figsize=(6, 4))
            
            timestamps = pd.to_datetime(pd.date_range(start=sim_date_str, periods=len(serie_temporal), freq='h'))
            
            # COnfiguração dos passos de tempo
            timestamps_filt = timestamps[INDICE_INICIAL:INDICE_FINAL]
            serie_temporal_filt = serie_temporal[INDICE_INICIAL:INDICE_FINAL]

            ax.plot(timestamps_filt, serie_temporal_filt, linewidth=2, color='#4682B4')
            
            stats_text = dados['estatisticas'].get('FREE SURFACE', '')
            titulo_completo = 'Nível do Mar'
            ax.set_title(f'{titulo_completo}\n{stats_text}', fontsize=14)
            ax.set_xlabel('Hora', fontsize=12)
            ax.set_ylabel('Nível do Mar (m)', fontsize=12)

            myFmt = mdates.DateFormatter('%Hh')
            ax.xaxis.set_major_formatter(myFmt)
            
            ax.grid(True)
            fig.tight_layout()
            nome_arquivo = 'grafico_sim_free_surface.png'
            caminho_completo = os.path.join(graficos_path, nome_arquivo)
            fig.savefig(caminho_completo)
            plt.close(fig)
            caminhos_graficos['FREE SURFACE'] = os.path.join('graficos_gerados', nome_arquivo)
    except Exception as e:
        print(f"AVISO: Não foi possível gerar o gráfico de Nível do Mar. Erro: {e}")

    return caminhos_graficos

# FUNÇÃO PRINCIPAL (salva o JSON e gráficos)

def main():
    # Verifica se o script 'app.py' forneceu o caminho da simulação
    if len(sys.argv) != 2:
        print("Uso: python extrair_dados.py <caminho_para_pasta_da_simulacao>")
        sys.exit(1) # Encerrar o programa se o caminho estiver faltando
        
    sim_path = sys.argv[1]
    sim_date_str = os.path.basename(sim_path)
    graficos_path = os.path.join(sim_path, 'graficos_gerados') # Cria a pasta para os gráficos
    os.makedirs(graficos_path, exist_ok=True)

    dados_simulacao = extrair_dados_simulacao(os.path.join(sim_path, '2d_res.slf')) # Extrai os dados da simulação
    dados_api = extrair_dados_api(sim_date_str) # Extrai os dados da API

    df_hist = pd.DataFrame(dados_api.get('historico', {})) # Converte os dados da API de dicionario em DataFrame
    df_prev = pd.DataFrame(dados_api.get('previsao', {}))

    graficos_hist = gerar_graficos_api(df_hist, 'historico', graficos_path) # Gera os graficos e salva como png
    graficos_prev = gerar_graficos_api(df_prev, 'previsao', graficos_path)
    graficos_sim = gerar_graficos_simulacao(dados_simulacao, graficos_path, sim_date_str)

    dados_simulacao['graficos'] = graficos_sim # Adiciona os caminhos dos gráficos ao dicionário 'dados_simulacao'
    
    # Gera o sumário executivo
    sumario, previsao_mancha, paragrafo_isl, paragrafo_simulacao = gerar_sumario_executivo(df_prev, dados_simulacao)

    # Monta o arquivo json (report_data.json)
    report_data = {
        'info': { 'data_simulacao': sim_date_str, 'data_atual': pd.Timestamp.now().strftime('%d/%m/%Y %H:%M'), 'local': 'Porto de Paranaguá, PR' },
        'analise': { 
            'paragrafo_sumario': sumario, 
            'paragrafo_previsao': previsao_mancha, # 'previsao' mudou para 'previsao_mancha'
            'paragrafo_isl': paragrafo_isl,         # --- NOVO PARÁGRAFO ADICIONADO ---
            'paragrafo_simulacao': paragrafo_simulacao
        },
        'dados_simulacao': dados_simulacao,
        'dados_api_historico': {'graficos': graficos_hist},
        'dados_api_previsao': {'graficos': graficos_prev},
    }

    with open(os.path.join(sim_path, 'report_data.json'), 'w', encoding='utf-8') as f:
        json.dump(report_data, f, indent=4, ensure_ascii=False) # 'ensure_ascii=False' garante que acentos

    print(f"Processo concluído! JSON e gráficos salvos em '{sim_path}'.")

if __name__ == '__main__':
    main()