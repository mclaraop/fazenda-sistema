# app.py - CONTROLE DE GADO | SUPABASE + FLASK | VERSÃO AJUSTADA PARA TABELA GADO (13/11/2025)
from flask import Flask, render_template, request, redirect, url_for, flash, Response
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime, timedelta
import csv
import io
import pandas as pd
import os
from dotenv import load_dotenv

# --- CARREGA .env ---
load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'supersecretkey_dev_2025')

# --- CONEXÃO COM SUPABASE ---
def get_db_connection():
    return psycopg2.connect(
        host=os.getenv('SUPABASE_HOST'),
        database=os.getenv('SUPABASE_DB', 'postgres'),
        user=os.getenv('SUPABASE_USER'),
        password=os.getenv('SUPABASE_PASSWORD'),
        port=os.getenv('SUPABASE_PORT', '5432'),
        cursor_factory=RealDictCursor
    )

# --- GANHO DIÁRIO ---
def ganho_diario(mes):
    # 0.4kg = 400g nos meses 5..11 (maio a novembro), 0.7kg nos outros
    return 0.4 if 5 <= mes <= 11 else 0.7

# --- PROJETAR PESO (a partir da última data/peso até data_fim) ---
def projetar_peso(data_inicio, peso_inicio, data_fim):
    if not data_inicio or not peso_inicio or peso_inicio <= 0:
        return 0.0
    try:
        d1 = datetime.strptime(str(data_inicio), '%Y-%m-%d')
        d2 = datetime.strptime(data_fim, '%Y-%m-%d')
    except:
        return 0.0
    if d2 <= d1:
        return round(float(peso_inicio), 1)
    peso = float(peso_inicio)
    current = d1 + timedelta(days=1)
    while current <= d2:
        peso += ganho_diario(current.month)
        current += timedelta(days=1)
    return round(peso, 1)

# --- OBTER PESAGENS a partir dos campos da tabela gado ---
# Retorna (ultima, penultima, entrada) onde cada item = (data_str, peso_float)
def get_pesagens_from_gado_row(row):
    # Sua tabela 'gado' tem:
    # data_entrada, peso_entrada,
    # penultima_pesagem_data, penultima_pesagem_peso,
    # ultima_pesagem_data, ultima_pesagem_peso
    pesagens = [
        (row.get('ultima_pesagem_data'), row.get('ultima_pesagem_peso')),
        (row.get('penultima_pesagem_data'), row.get('penultima_pesagem_peso')),
        (row.get('data_entrada'), row.get('peso_entrada')),
    ]
    ultima = penultima = entrada = None
    for d, p in pesagens:
        if d and p is not None:
            try:
                p_float = float(p)
            except:
                continue
            if p_float > 0:
                if not ultima:
                    ultima = (str(pd.to_datetime(d).strftime('%Y-%m-%d')), p_float)
                elif not penultima:
                    penultima = (str(pd.to_datetime(d).strftime('%Y-%m-%d')), p_float)
                elif not entrada:
                    entrada = (str(pd.to_datetime(d).strftime('%Y-%m-%d')), p_float)
                    break
    return ultima, penultima or entrada, entrada

# --- ROTA PRINCIPAL ---
@app.route('/')
def index():
    conn = get_db_connection()
    c = conn.cursor()

    # filtros
    fazenda = request.args.get('fazenda', '')
    sexo = request.args.get('sexo', '')
    raca = request.args.get('raca', '')
    localidade = request.args.get('localidade', '')
    data_futura = request.args.get('data_futura', datetime.today().strftime('%Y-%m-%d'))

    query = "SELECT * FROM gado WHERE 1=1"
    params = []
    if fazenda:
        query += " AND COALESCE(fazenda_atual, '') = %s"
        params.append(fazenda)
    if sexo:
        query += " AND UPPER(COALESCE(sexo, '')) = %s"
        params.append(sexo.upper())
    if raca:
        query += " AND COALESCE(raca, '') ILIKE %s"
        params.append(f'%{raca}%')
    if localidade:
        query += " AND COALESCE(localidade_atual, '') ILIKE %s"
        params.append(f'%{localidade}%')

    # ordenar por id_usual para consistência
    query += " ORDER BY id_usual"

    c.execute(query, params)
    rows = c.fetchall()

    animais = []
    hoje = datetime.today().strftime('%Y-%m-%d')

    for row in rows:
        ultima, penultima, entrada = get_pesagens_from_gado_row(row)

        data_ultima = data_penultima = data_entrada = None
        peso_ultimo = peso_penultimo = peso_entrada = 0.0

        if ultima:
            data_ultima, peso_ultimo = ultima
        if penultima:
            data_penultima, peso_penultimo = penultima
        if entrada:
            data_entrada, peso_entrada = entrada

        peso_hoje = projetar_peso(data_ultima, peso_ultimo, hoje) if ultima else (peso_entrada or 0.0)
        peso_futuro = projetar_peso(data_ultima, peso_ultimo, data_futura) if ultima else (peso_entrada or 0.0)

        # GMD = ganho médio diário entre as duas últimas pesagens
        gmd = 0.0
        if penultima and ultima and data_ultima != data_penultima:
            try:
                dias = (datetime.strptime(data_ultima, '%Y-%m-%d') - datetime.strptime(data_penultima, '%Y-%m-%d')).days
                gmd = round((peso_ultimo - peso_penultimo) / dias, 3) if dias > 0 else 0.0
            except:
                gmd = 0.0

        animais.append({
            'id_usual': row.get('id_usual'),
            'sexo': (row.get('sexo') or 'N/I').upper(),
            'raca': row.get('raca') or 'N/I',
            'localidade': row.get('localidade_atual') or 'N/I',
            'fazenda_nome': row.get('fazenda_atual') or 'N/I',
            'peso_hoje': peso_hoje,
            'peso_futuro': peso_futuro,
            'gmd': gmd
        })

    # Estatísticas (peso médio usando projeção até hoje)
    pesos_hoje = []
    for row in rows:
        ultima, _, _ = get_pesagens_from_gado_row(row)
        if ultima:
            data_ultima, peso_ultimo = ultima
            peso_calc = projetar_peso(data_ultima, peso_ultimo, hoje)
            if peso_calc and peso_calc > 0:
                pesos_hoje.append(peso_calc)
        else:
            # se não há última pesagem, usar peso de entrada (se existir)
            p_in = row.get('peso_entrada')
            try:
                p_in = float(p_in) if p_in is not None else None
            except:
                p_in = None
            if p_in and p_in > 0:
                pesos_hoje.append(p_in)

    peso_medio = round(sum(pesos_hoje) / len(pesos_hoje), 1) if pesos_hoje else 0.0
    total_animais = len(rows)

    # lista de fazendas para filtro (distinct)
    c.execute("SELECT DISTINCT COALESCE(fazenda_atual, '') as nome FROM gado WHERE COALESCE(fazenda_atual, '') <> '' ORDER BY nome")
    fazendas = [r['nome'] for r in c.fetchall()]

    conn.close()
    return render_template(
        'index.html',
        animais=animais,
        peso_medio=peso_medio,
        total_animais=total_animais,
        num_fazendas=len(fazendas),
        data_futura=data_futura,
        fazendas=fazendas
    )

# --- BUSCAR ANIMAL POR id_usual ---
@app.route('/buscar_animal', methods=['POST'])
def buscar_animal():
    numero = request.form.get('numero_brinco', '').strip()
    if not numero:
        flash('Digite um identificador (id_usual)!', 'danger')
        return redirect(url_for('index'))

    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT * FROM gado WHERE id_usual = %s", (numero,))
    row = c.fetchone()
    conn.close()

    if not row:
        flash('Animal não encontrado!', 'danger')
        return redirect(url_for('index'))

    ultima, penultima, entrada = get_pesagens_from_gado_row(row)
    hoje = datetime.today().strftime('%Y-%m-%d')

    peso_hoje = projetar_peso(ultima[0], ultima[1], hoje) if ultima else (entry := row.get('peso_entrada') or 0.0)
    peso_futuro = peso_hoje  # quando buscado, usar hoje como futuro por padrão
    gmd = 0.0
    if penultima and ultima:
        try:
            dias = (datetime.strptime(ultima[0], '%Y-%m-%d') - datetime.strptime(penultima[0], '%Y-%m-%d')).days
            gmd = round((ultima[1] - penultima[1]) / dias, 3) if dias > 0 else 0.0
        except:
            gmd = 0.0

    animal_dict = {
        'id_usual': row.get('id_usual'),
        'sexo': (row.get('sexo') or 'N/I').upper(),
        'raca': row.get('raca') or 'N/I',
        'localidade': row.get('localidade_atual') or 'N/I',
        'fazenda_nome': row.get('fazenda_atual') or 'N/I',
        'peso_hoje': peso_hoje,
        'peso_futuro': peso_futuro,
        'gmd': gmd
    }

    return render_template(
        'index.html',
        animais=[animal_dict],
        peso_medio=0,
        total_animais=1,
        num_fazendas=1,
        data_futura=hoje,
        fazendas=[],
        busca_realizada=True
    )

# --- IMPORTAR PLANILHA PARA A TABELA gado ---
@app.route('/importar_planilha', methods=['GET', 'POST'])
def importar_planilha():
    if request.method == 'POST':
        file = request.files.get('arquivo')
        if not file or not file.filename.lower().endswith('.xlsx'):
            flash('Selecione um arquivo .xlsx válido', 'danger')
            return redirect(url_for('index'))

        try:
            df = pd.read_excel(file, header=0)
            # normalize column names (strip)
            df.columns = [str(c).strip() for c in df.columns]

            # require that id_usual exists in the sheet
            if not any(col.lower() == 'id_usual' or col.lower() == 'id_usual' for col in df.columns):
                # check for possible case variants
                if 'id_usual' not in [c.lower() for c in df.columns]:
                    # try to find likely id column names
                    possible = [c for c in df.columns if 'id' in c.lower() and 'usual' in c.lower()]
                    if not possible:
                        flash('A planilha precisa ter a coluna "id_usual".', 'danger')
                        return redirect(url_for('index'))

            # drop rows where id_usual is missing
            df['id_usual'] = df[[c for c in df.columns if c.lower() == 'id_usual' or c.lower().endswith('id_usual')][0]].astype(str).str.strip()
            df = df.dropna(subset=['id_usual'])
            df = df[df['id_usual'] != '']

            conn = get_db_connection()
            conn.autocommit = False
            c = conn.cursor()
            c.execute("SET statement_timeout = '300s'")

            count = 0
            # map columns robustly by lower-case names
            colmap = {col.lower(): col for col in df.columns}
            def get_val(row, key):
                return row.get(colmap.get(key.lower())) if colmap.get(key.lower()) else None

            for _, r in df.iterrows():
                id_usual = str(get_val(r, 'id_usual')).strip()
                if not id_usual:
                    continue

                sexo = get_val(r, 'sexo') or None
                raca = get_val(r, 'raca') or None
                fornecedor = get_val(r, 'fornecedor') or None
                localidade_atual = get_val(r, 'localidade_atual') or None
                fazenda_atual = get_val(r, 'fazenda_atual') or None

                def to_date(v):
                    if pd.isna(v) or v is None:
                        return None
                    try:
                        return pd.to_datetime(v, dayfirst=True).strftime('%Y-%m-%d')
                    except:
                        return None

                def to_float(v):
                    if pd.isna(v) or v is None:
                        return None
                    try:
                        s = str(v).replace(',', '.').replace('m', '')
                        return float(s)
                    except:
                        return None

                data_entrada = to_date(get_val(r, 'data_entrada'))
                peso_entrada = to_float(get_val(r, 'peso_entrada'))
                penultima_pesagem_data = to_date(get_val(r, 'penultima_pesagem_data'))
                penultima_pesagem_idade = to_float(get_val(r, 'penultima_pesagem_idade'))
                penultima_pesagem_peso = to_float(get_val(r, 'penultima_pesagem_peso'))
                ultima_pesagem_data = to_date(get_val(r, 'ultima_pesagem_data'))
                ultima_pesagem_idade = to_float(get_val(r, 'ultima_pesagem_idade'))
                ultima_pesagem_peso = to_float(get_val(r, 'ultima_pesagem_peso'))

                # INSERT com ON CONFLICT para atualizar se já existir id_usual
                c.execute("""
                    INSERT INTO gado (
                        id_usual, sexo, raca, fornecedor, localidade_atual, fazenda_atual,
                        data_entrada, peso_entrada,
                        penultima_pesagem_data, penultima_pesagem_idade, penultima_pesagem_peso,
                        ultima_pesagem_data, ultima_pesagem_idade, ultima_pesagem_peso
                    ) VALUES (
                        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                    )
                    ON CONFLICT (id_usual) DO UPDATE SET
                        sexo = EXCLUDED.sexo,
                        raca = EXCLUDED.raca,
                        fornecedor = EXCLUDED.fornecedor,
                        localidade_atual = EXCLUDED.localidade_atual,
                        fazenda_atual = EXCLUDED.fazenda_atual,
                        data_entrada = EXCLUDED.data_entrada,
                        peso_entrada = EXCLUDED.peso_entrada,
                        penultima_pesagem_data = EXCLUDED.penultima_pesagem_data,
                        penultima_pesagem_idade = EXCLUDED.penultima_pesagem_idade,
                        penultima_pesagem_peso = EXCLUDED.penultima_pesagem_peso,
                        ultima_pesagem_data = EXCLUDED.ultima_pesagem_data,
                        ultima_pesagem_idade = EXCLUDED.ultima_pesagem_idade,
                        ultima_pesagem_peso = EXCLUDED.ultima_pesagem_peso
                """, (
                    id_usual, sexo, raca, fornecedor, localidade_atual, fazenda_atual,
                    data_entrada, peso_entrada,
                    penultima_pesagem_data, penultima_pesagem_idade, penultima_pesagem_peso,
                    ultima_pesagem_data, ultima_pesagem_idade, ultima_pesagem_peso
                ))
                count += 1

            conn.commit()
            conn.close()
            flash(f'{count} registros importados/atualizados com sucesso na tabela GADO!', 'success')
            return redirect(url_for('index'))

        except Exception as e:
            if 'conn' in locals():
                conn.rollback()
            flash(f'Erro ao importar: {str(e)}', 'danger')
            import traceback
            traceback.print_exc()
            return redirect(url_for('index'))

    return render_template('importar.html')

# --- CADASTRAR NOVO ANIMAL (insere em gado) ---
@app.route('/cadastro', methods=['GET', 'POST'])
def cadastro():
    if request.method == 'POST':
        try:
            id_usual = request.form['id_usual'].strip()
            sexo = request.form['sexo'].strip().upper()
            raca = request.form.get('raca', '').strip()
            localidade_atual = request.form.get('localidade_atual', '').strip()
            fazenda_atual = request.form.get('fazenda_atual', '').strip()
            data_entrada = request.form.get('data_entrada') or None

            peso_entrada = request.form.get('peso_entrada')
            if peso_entrada:
                peso_entrada = float(peso_entrada.replace(',', '.'))
            else:
                peso_entrada = None

            conn = get_db_connection()
            c = conn.cursor()

            c.execute("""
                INSERT INTO gado (
                    id_usual, sexo, raca, fornecedor, localidade_atual,
                    fazenda_atual, data_entrada, peso_entrada
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (id_usual) DO UPDATE SET
                    sexo = EXCLUDED.sexo,
                    raca = EXCLUDED.raca,
                    localidade_atual = EXCLUDED.localidade_atual,
                    fazenda_atual = EXCLUDED.fazenda_atual,
                    data_entrada = EXCLUDED.data_entrada,
                    peso_entrada = EXCLUDED.peso_entrada
            """, (id_usual, sexo, raca, None, localidade_atual,
                  fazenda_atual, data_entrada, peso_entrada))

            conn.commit()
            conn.close()

            flash('Animal cadastrado/atualizado com sucesso!', 'success')
            return redirect(url_for('index'))

        except Exception as e:
            flash(f'Erro: {str(e)}', 'danger')

    # lista de fazendas existentes
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("""
        SELECT DISTINCT COALESCE(fazenda_atual, '') AS nome
        FROM gado
        WHERE COALESCE(fazenda_atual, '') <> ''
        ORDER BY nome
    """)
    fazendas = [r['nome'] for r in c.fetchall()]
    conn.close()

    return render_template('cadastro.html', fazendas=fazendas)


# --- EDITAR (por id_usual) ---
@app.route('/editar/<id_usual>', methods=['GET', 'POST'])
def editar_animal(id_usual):
    conn = get_db_connection()
    c = conn.cursor()
    if request.method == 'POST':
        fazenda_atual = request.form.get('fazenda')
        sexo = request.form.get('sexo').upper()
        raca = request.form.get('raca')
        localidade = request.form.get('localidade')
        # atualiza
        c.execute("""
            UPDATE gado
            SET sexo=%s, raca=%s, localidade_atual=%s, fazenda_atual=%s
            WHERE id_usual=%s
        """, (sexo, raca, localidade, fazenda_atual, id_usual))
        conn.commit()
        conn.close()
        flash('Animal atualizado!', 'success')
        return redirect(url_for('index'))

    c.execute("SELECT * FROM gado WHERE id_usual = %s", (id_usual,))
    animal = c.fetchone()
    c.execute("SELECT DISTINCT COALESCE(fazenda_atual, '') as nome FROM gado WHERE COALESCE(fazenda_atual, '') <> '' ORDER BY nome")
    fazendas = [r['nome'] for r in c.fetchall()]
    conn.close()
    return render_template('editar.html', animal=animal, fazendas=fazendas)

# --- EXCLUIR (por id_usual) ---
@app.route('/excluir/<id_usual>')
def excluir_animal(id_usual):
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("DELETE FROM gado WHERE id_usual = %s", (id_usual,))
    conn.commit()
    conn.close()
    flash('Animal excluído!', 'success')
    return redirect(url_for('index'))

# --- EXPORTAR CSV (todos os campos de gado) ---
@app.route('/exportar_csv')
def exportar_csv():
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT * FROM gado ORDER BY id_usual")
    rows = c.fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)

    # header com as colunas retornadas
    if rows:
        header = list(rows[0].keys())
    else:
        # header padrão
        header = ['id_usual','sexo','raca','fornecedor','localidade_atual','fazenda_atual','data_entrada','peso_entrada',
                  'penultima_pesagem_data','penultima_pesagem_idade','penultima_pesagem_peso',
                  'ultima_pesagem_data','ultima_pesagem_idade','ultima_pesagem_peso']
    writer.writerow(header)
    for row in rows:
        writer.writerow([row.get(h) for h in header])

    output.seek(0)
    return Response(
        output,
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=gado_export.csv'}
    )

# --- GRAFICOS ---
@app.route('/grafico')
def grafico():
    import unicodedata

    def normalize_str(s):
        """Remove acentos e deixa em maiúsculas"""
        if not s:
            return ''
        return ''.join(c for c in unicodedata.normalize('NFD', s.upper()) if unicodedata.category(c) != 'Mn')

    conn = get_db_connection()
    c = conn.cursor()

    # Agrupa por peso atual (usa última pesagem disponível)
    c.execute("""
        SELECT
            COALESCE(ultima_pesagem_peso, penultima_pesagem_peso, peso_entrada) AS peso_atual,
            COALESCE(fazenda_atual, 'Sem Fazenda') AS fazenda_nome,
            COUNT(*) AS total
        FROM gado
        GROUP BY peso_atual, fazenda_nome
    """)
    rows = c.fetchall()

    # Faixas de peso
    faixas = ["Até 180kg", "181-210kg", "211-240kg", "241-270kg", "271-300kg",
              "301-330kg", "331-360kg", "361-390kg", "391-420kg", "Acima de 420kg"]
    limites = [0, 180, 210, 240, 270, 300, 330, 360, 390, 420, float('inf')]

    # Inicializa contadores para as duas fazendas
    santa_barbara = [0] * len(faixas)
    santa_lucia = [0] * len(faixas)

    for row in rows:
        peso = row['peso_atual']
        fazenda = normalize_str(str(row['fazenda_nome']))

        if peso is None:
            continue
        try:
            peso = float(peso)
        except:
            continue

        # Identifica faixa
        for i in range(len(limites) - 1):
            if limites[i] < peso <= limites[i + 1]:

                if "BARB" in fazenda:        # Santa Bárbara
                    santa_barbara[i] += row['total']
                elif "LUCIA" in fazenda:     # Santa Lúcia
                    santa_lucia[i] += row['total']
                break

    dados_faixas = {
        'faixas': faixas,
        'santa_barbara': santa_barbara,
        'santa_lucia': santa_lucia
    }

    # Total por fazenda (gráfico 2)
    c.execute("""
        SELECT COALESCE(fazenda_atual, 'Sem Fazenda') as nome, COUNT(*) as total
        FROM gado
        GROUP BY nome
        ORDER BY total DESC
    """)
    rows = c.fetchall()

    dados_fazendas = {
        'labels': [r['nome'] for r in rows],
        'values': [r['total'] for r in rows]
    }

    # Total por raça (gráfico 3)
    c.execute("""
        SELECT raca, COUNT(*) as total
        FROM gado
        WHERE raca IS NOT NULL AND raca <> ''
        GROUP BY raca
        ORDER BY total DESC
    """)
    rows = c.fetchall()

    dados_racas = {
        'labels': [r['raca'] for r in rows],
        'values': [r['total'] for r in rows]
    }

    conn.close()

    return render_template(
        'grafico.html',
        dados_faixas=dados_faixas,
        dados_fazendas=dados_fazendas,
        dados_racas=dados_racas
    )

# -------- NÍVEL DO MÓDULO ----------
if __name__ == '__main__':
    port = int(os.environ.get("PORT", 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
