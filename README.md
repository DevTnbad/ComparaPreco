# ComparaPreço Social

Sistema simples em Flask + SQLite para comparar dois ou mais produtos pelo custo por litro ou por kilo.

## O que esta versão faz

- compara 2 ou mais produtos
- aceita somente as unidades **Litro** e **Kilo**
- campo **Preço** recebe apenas números:
  - `5` = `R$ 0,05`
  - `55` = `R$ 0,55`
  - `550` = `R$ 5,50`
- campo **Peso/Volume** recebe apenas números:
  - em **Litro**: `350` = `0,350 Litro`
  - em **Kilo**: `1500` = `1,500 Kilo`
- ordena do mais vantajoso para o mais caro
- colore os cards do verde ao vermelho
- mostra a economia percentual:
  - com 2 itens: economia vs mais caro
  - com 3 ou mais itens: economia vs 2º lugar e vs mais caro
- salva tudo no histórico
- permite buscar o histórico pelo nome do produto

## Como rodar

```bash
python -m venv .venv
```

### Windows

```bash
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Abra no navegador:

```text
http://127.0.0.1:5000
```
