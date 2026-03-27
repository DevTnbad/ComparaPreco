from __future__ import annotations

import sqlite3
import unicodedata
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

from flask import Flask, flash, g, render_template, request

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / 'comparador.db'

app = Flask(__name__)
app.config['SECRET_KEY'] = 'dev-change-this-key'

ALLOWED_UNITS = {'l', 'kg'}


def get_db() -> sqlite3.Connection:
    if 'db' not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_: Any) -> None:
    db = g.pop('db', None)
    if db is not None:
        db.close()


def init_db() -> None:
    schema = '''
    CREATE TABLE IF NOT EXISTS comparisons (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        establishment TEXT,
        search_name TEXT NOT NULL,
        search_name_normalized TEXT NOT NULL,
        base_type TEXT NOT NULL,
        best_item_name TEXT NOT NULL,
        best_unit_price REAL NOT NULL
    );

    CREATE TABLE IF NOT EXISTS comparison_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        comparison_id INTEGER NOT NULL,
        product_name TEXT NOT NULL,
        product_name_normalized TEXT NOT NULL,
        quantity REAL NOT NULL,
        unit TEXT NOT NULL,
        price REAL NOT NULL,
        establishment TEXT,
        normalized_amount REAL NOT NULL,
        base_unit TEXT NOT NULL,
        unit_price REAL NOT NULL,
        ranking_position INTEGER NOT NULL,
        color_class TEXT NOT NULL,
        FOREIGN KEY (comparison_id) REFERENCES comparisons (id) ON DELETE CASCADE
    );
    '''
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute('PRAGMA foreign_keys = ON')
        conn.executescript(schema)
        conn.commit()


def only_digits(value: str) -> str:
    return ''.join(char for char in str(value) if char.isdigit())


def parse_price_cents(value: str) -> float:
    digits = only_digits(value)
    if not digits:
        raise ValueError('No campo Preço, digite somente números. Ex.: 5 = R$ 0,05 | 550 = R$ 5,50.')

    cents = int(digits)
    if cents <= 0:
        raise ValueError('O preço deve ser maior que zero.')

    return cents / 100


def parse_measure_to_base(value: str, unit: str) -> float:
    digits = only_digits(value)
    if not digits:
        raise ValueError(
            'No campo Peso/Volume, digite somente números. Ex.: 350 em Litro = 0,350 Litro | 1500 em Kilo = 1,500 Kilo.'
        )

    amount = int(digits)
    if amount <= 0:
        raise ValueError('O peso/volume deve ser maior que zero.')

    unit = unit.strip().lower()
    if unit not in ALLOWED_UNITS:
        raise ValueError('Unidade inválida. Use apenas Litro ou Kilo.')

    return amount / 1000


def normalize_product_name(name: str) -> str:
    return ' '.join(name.strip().lower().split())


def normalize_for_search(text: str) -> str:
    basic = normalize_product_name(text)
    return ''.join(
        char for char in unicodedata.normalize('NFD', basic) if unicodedata.category(char) != 'Mn'
    )


def format_brl(value: float) -> str:
    text = f'{value:,.2f}'
    return text.replace(',', 'X').replace('.', ',').replace('X', '.')


def format_measure_br(value: float, unit: str) -> str:
    label = 'Litro' if unit == 'L' else 'Kilo'
    text = f'{value:,.3f}'.replace(',', 'X').replace('.', ',').replace('X', '.')
    return f'{text} {label}'


def format_percent(value: float) -> str:
    return f'{value:.2f}'.replace('.', ',')


def build_color_classes(sorted_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    total = len(sorted_items)
    if total == 1:
        sorted_items[0]['color_class'] = 'rank-best'
        sorted_items[0]['ranking_position'] = 1
        return sorted_items

    palette = ['rank-best', 'rank-good', 'rank-mid', 'rank-bad', 'rank-worst']
    for index, item in enumerate(sorted_items):
        ratio = index / max(total - 1, 1)
        palette_index = min(int(round(ratio * (len(palette) - 1))), len(palette) - 1)
        item['color_class'] = palette[palette_index]
        item['ranking_position'] = index + 1
    return sorted_items


def enrich_savings(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not items:
        return items

    best = items[0]
    best['economy_vs_second'] = None
    best['economy_vs_expensive'] = None

    if len(items) >= 2:
        second = items[1]
        economy_second = ((second['unit_price'] - best['unit_price']) / second['unit_price']) * 100
        if len(items) == 2:
            best['economy_vs_expensive'] = economy_second
        else:
            best['economy_vs_second'] = economy_second
            most_expensive = items[-1]
            economy_expensive = ((most_expensive['unit_price'] - best['unit_price']) / most_expensive['unit_price']) * 100
            best['economy_vs_expensive'] = economy_expensive

    return items


def validate_items(form: dict[str, Any]) -> list[dict[str, Any]]:
    names = form.getlist('product_name')
    measures = form.getlist('measure')
    units = form.getlist('unit')
    prices = form.getlist('price')
    establishments = form.getlist('item_establishment')

    items: list[dict[str, Any]] = []
    for idx, name in enumerate(names):
        name = name.strip()
        measure_raw = measures[idx].strip()
        unit = units[idx].strip().lower()
        price_raw = prices[idx].strip()
        establishment = establishments[idx].strip()

        if not any([name, measure_raw, price_raw]):
            continue

        if not name or not measure_raw or not price_raw or not unit:
            raise ValueError(f'Preencha todos os campos do item {idx + 1}.')

        measure_in_base = parse_measure_to_base(measure_raw, unit)
        price = parse_price_cents(price_raw)
        base_unit = 'L' if unit == 'l' else 'KG'
        unit_price = price / measure_in_base

        items.append(
            {
                'product_name': name,
                'product_name_normalized': normalize_product_name(name),
                'product_name_search': normalize_for_search(name),
                'quantity': measure_in_base,
                'unit': base_unit,
                'price': price,
                'item_establishment': establishment,
                'normalized_amount': measure_in_base,
                'base_unit': base_unit,
                'unit_price': unit_price,
                'price_display': format_brl(price),
                'measure_display': format_measure_br(measure_in_base, base_unit),
                'unit_price_display': format_brl(unit_price),
            }
        )

    if len(items) < 2:
        raise ValueError('Digite pelo menos 2 produtos para comparar.')

    base_types = {item['base_unit'] for item in items}
    if len(base_types) != 1:
        raise ValueError('Compare apenas produtos do mesmo tipo: todos em Litro ou todos em Kilo.')

    items.sort(key=lambda item: item['unit_price'])
    items = build_color_classes(items)
    return enrich_savings(items)


def save_comparison(items: list[dict[str, Any]], establishment: str) -> int:
    db = get_db()
    first_name = items[0]['product_name_normalized']
    first_name_search = items[0]['product_name_search']
    created_at = datetime.now().strftime('%d/%m/%Y %H:%M')
    cursor = db.cursor()
    cursor.execute(
        '''
        INSERT INTO comparisons (
            created_at, establishment, search_name, search_name_normalized, base_type, best_item_name, best_unit_price
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ''',
        (
            created_at,
            establishment,
            first_name,
            first_name_search,
            items[0]['base_unit'],
            items[0]['product_name'],
            items[0]['unit_price'],
        ),
    )
    comparison_id = cursor.lastrowid

    for item in items:
        cursor.execute(
            '''
            INSERT INTO comparison_items (
                comparison_id, product_name, product_name_normalized, quantity, unit, price, establishment,
                normalized_amount, base_unit, unit_price, ranking_position, color_class
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (
                comparison_id,
                item['product_name'],
                item['product_name_search'],
                item['quantity'],
                item['unit'],
                item['price'],
                item['item_establishment'] or establishment,
                item['normalized_amount'],
                item['base_unit'],
                item['unit_price'],
                item['ranking_position'],
                item['color_class'],
            ),
        )

    db.commit()
    return comparison_id


def get_history(search: str = '') -> list[sqlite3.Row]:
    db = get_db()

    if search:
        normalized_search = normalize_for_search(search)
        query = '''
        SELECT DISTINCT c.id, c.created_at, c.establishment, c.search_name, c.best_item_name, c.base_type, c.best_unit_price
        FROM comparisons c
        JOIN comparison_items i ON i.comparison_id = c.id
        WHERE i.product_name_normalized LIKE ?
        ORDER BY c.id DESC
        '''
        return db.execute(query, (f'%{normalized_search}%',)).fetchall()

    return db.execute(
        '''
        SELECT id, created_at, establishment, search_name, best_item_name, base_type, best_unit_price
        FROM comparisons
        ORDER BY id DESC
        '''
    ).fetchall()



def get_items_for_comparison(comparison_id: int) -> list[dict[str, Any]]:
    db = get_db()
    rows = db.execute(
        '''
        SELECT product_name, quantity, unit, price, establishment, unit_price, base_unit, ranking_position, color_class
        FROM comparison_items
        WHERE comparison_id = ?
        ORDER BY ranking_position ASC
        ''',
        (comparison_id,),
    ).fetchall()

    items: list[dict[str, Any]] = []
    for row in rows:
        base_unit = row['base_unit']
        items.append(
            {
                'product_name': row['product_name'],
                'quantity': row['quantity'],
                'unit': row['unit'],
                'price': row['price'],
                'establishment': row['establishment'],
                'unit_price': row['unit_price'],
                'base_unit': base_unit,
                'ranking_position': row['ranking_position'],
                'color_class': row['color_class'],
                'price_display': format_brl(row['price']),
                'measure_display': format_measure_br(row['quantity'], base_unit),
                'unit_price_display': format_brl(row['unit_price']),
            }
        )
    return enrich_savings(items)


@app.context_processor
def inject_helpers() -> dict[str, Any]:
    return {
        'format_brl': format_brl,
        'format_measure_br': format_measure_br,
        'format_percent': format_percent,
    }


@app.route('/', methods=['GET', 'POST'])
def index():
    results: list[dict[str, Any]] = []
    establishment = ''

    if request.method == 'POST':
        establishment = request.form.get('comparison_establishment', '').strip()
        try:
            results = validate_items(request.form)
            save_comparison(results, establishment)
            flash('Comparação realizada e salva no histórico.', 'success')
        except ValueError as exc:
            flash(str(exc), 'danger')

    return render_template('index.html', results=results, establishment=establishment)


@app.route('/history')
def history():
    search = request.args.get('q', '').strip()
    comparisons = get_history(search)
    history_data = []
    for comparison in comparisons:
        history_data.append(
            {
                'comparison': comparison,
                'rows': get_items_for_comparison(comparison['id']),
            }
        )
    return render_template('history.html', history_data=history_data, search=search)


if __name__ == '__main__':
    init_db()
    app.run(debug=True)
