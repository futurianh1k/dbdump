# dbdump

PostgreSQL 데이터베이스를 로컬로 덤프하는 Python 스크립트.

## 설치

```bash
pip install -r requirements.txt
```

## 사용법

```bash
# 모든 테이블을 CSV로 덤프 (기본: ./dump 디렉터리)
python dump_db.py

# SQL 파일 하나로 덤프 (스키마 + INSERT 문)
python dump_db.py --format sql

# 특정 스키마만
python dump_db.py --schema public

# 특정 테이블만
python dump_db.py --tables users,jobs

# 출력 위치 지정
python dump_db.py --out ./mybackup
```

## 접속 정보

기본값은 `dump_db.py` 상단의 `DEFAULTS`에 정의되어 있으며, 다음 환경 변수로 덮어쓸 수 있습니다.

- `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`

```bash
PGPASSWORD=secret python dump_db.py
```
