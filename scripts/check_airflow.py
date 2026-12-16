import requests
from bs4 import BeautifulSoup

BASE = 'http://127.0.0.1:8081'

def session():
    s = requests.Session()
    r = s.get(BASE + '/login/', timeout=15)
    r.raise_for_status()
    token = BeautifulSoup(r.text, 'html.parser').select_one('input[name=csrf_token]')['value']
    r = s.post(BASE + '/login/', data={'csrf_token': token, 'username': 'airflow', 'password': 'airflow'}, timeout=15)
    r.raise_for_status()
    return s

if __name__ == '__main__':
    s = session()
    r = s.get(BASE + '/api/v1/dags/company_data_pipeline/dagRuns?limit=5&order_by=-execution_date', timeout=15)
    print(r.status_code, r.text)
