import psycopg

URL = "postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation"
with psycopg.connect(URL, autocommit=True) as c:
    rows = c.execute(
        "SELECT r.id FROM runs r JOIN campaigns c ON r.id = c.run_id WHERE c.id IN (%s, %s)",
        ("c1ed8eb2-c07c-409c-a953-42af3f5e1ab3", "4c29ca0b-59b7-494a-8dea-a4ba71eb0db6"),
    ).fetchall()
    for row in rows:
        print(type(row[0]), row[0])
