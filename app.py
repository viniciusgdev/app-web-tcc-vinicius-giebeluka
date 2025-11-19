# UNIVERSIDADE FEDERAL DO PARANÁ - CAMPUS PONTAL DO PARANÁ - CENTRO DE ESTUDOS DO MAR
# APLICATIVO WEB DESENVOLVIDO COMO PARTE DO TRABALHO DE CONCLUSÃO DE CURSO PARA OBTENÇÃO DO TÍTULO DE BACHAREL EM ENGENHARIA AMBIENTAL E SANITÁRIA
# DISCENTE: VINÍCIUS ROBERTO GIEBELUKA
# ORIENTADOR: EDUARDO DE PAULA KIRINUS

#bibliotecas
import os
import subprocess
import json
from flask import Flask, render_template, request, send_from_directory
import pandas as pd

app = Flask(__name__)

# Define o diretório base para as simulações
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
SIMULATIONS_DIR = os.path.join(BASE_DIR, 'simulations')

# Renderiza a página inicial com o seletor de data.

@app.route('/')
def index():
    return render_template('index.html')

# Renderiza a página do relatório.

@app.route('/relatorio', methods=['POST'])
def gerar_relatorio():
    """
    Recebe a data, executa o extrator e renderiza a página do relatório.
    """
    sim_date_str = request.form['sim_date']
    sim_path = os.path.join(SIMULATIONS_DIR, sim_date_str)
    slf_path = os.path.join(sim_path, '2d_res.slf')
    
    if not os.path.exists(slf_path):
        return f"<h1>Erro: Simulação para a data {sim_date_str} não encontrada.</h1>", 404

    # Roda o script extrator
    print(f"Executando o extrator para a simulação em: {sim_path}")
    try:
        python_executable = os.path.join(BASE_DIR, 'venv', 'bin', 'python3') if os.path.exists(os.path.join(BASE_DIR, '.venv')) else 'python3'
        subprocess.run([python_executable, 'extrair_dados.py', sim_path], check=True)
    except subprocess.CalledProcessError as e:
        return f"<h1>Erro ao executar o script extrator: {e}</h1>", 500
        
    # Carrega os dados do JSON
    report_data_path = os.path.join(sim_path, 'report_data.json')
    with open(report_data_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    # Renderiza o GIF
    fig_out_path = os.path.join(sim_date_str, 'fig_out')
    gif_path = None
    for f in os.listdir(os.path.join(SIMULATIONS_DIR, fig_out_path)):
        if f.lower().endswith('.gif'):
            gif_path = os.path.join(fig_out_path, f)
            break

    # Renderiza os frames da mancha de óleo
    frames_info = []
    start_date = pd.to_datetime(sim_date_str)
    frame_files = sorted([f for f in os.listdir(os.path.join(SIMULATIONS_DIR, fig_out_path)) if f.lower().endswith('.png')])
    for i, f in enumerate(frame_files):
        frame_timestamp = start_date + pd.Timedelta(hours=i)
        frames_info.append({
            'path': os.path.join(fig_out_path, f),
            'caption': frame_timestamp.strftime('%d/%m/%Y %H:%M')
        })

    # Pega os caminhos dos gráficos gerados (no JSON)
    graficos_simulacao = data.get('dados_simulacao', {}).get('graficos', {})
    graficos_api_hist = data.get('dados_api_historico', {}).get('graficos', {})
    graficos_api_prev = data.get('dados_api_previsao', {}).get('graficos', {})

    return render_template('relatorio.html', 
                           data=data,
                           gif_path=gif_path,
                           frames=frames_info,
                           graficos_sim=graficos_simulacao,
                           graficos_hist=graficos_api_hist,
                           graficos_prev=graficos_api_prev
                          )


@app.route('/simulations/<path:filepath>')
def serve_simulation_file(filepath):
    """Serve arquivos diretamente da pasta de simulações."""
    return send_from_directory(SIMULATIONS_DIR, filepath)

if __name__ == '__main__':
  
    app.run(debug=True)