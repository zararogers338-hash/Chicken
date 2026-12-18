"""Test the packaged Kun service using a separate HTTP client and SQLite reader."""
import json
from http.client import HTTPConnection
from pathlib import Path
import re
import select
import sqlite3
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
demo = root / "bin/observations"
expected = ['HTTP 201 {"saved":true}', 'HTTP 422 {"error":"invalid count"}',
            'HTTP 201 {"saved":true}',
            'HTTP 200 [{"species":"信天翁","count":5,"latest":"2024-02-29T01:30:00.000Z"}]']
assert subprocess.check_output([demo],timeout=25).decode().splitlines() == expected
assert subprocess.check_output([root/"bin/kun","run","--checked",root/"examples/observations.kun"],
                               timeout=65).decode().splitlines() == expected

def request(method, body, status, path="/observations", kind="application/json"):
    connection = HTTPConnection("127.0.0.1",port,timeout=8)
    try:
        if not isinstance(body, bytes):
            body=json.dumps(body,ensure_ascii=False).encode()
        connection.request(method,path,body,{"Content-Type":kind})
        response=connection.getresponse()
        data=response.read()
        assert response.status == status, (response.status,status,data)
        if method=="HEAD":
            assert not data
            return
        assert response.getheader("Content-Type").startswith("application/json")
        return json.loads(data)
    finally:
        connection.close()

with tempfile.TemporaryDirectory() as folder:
    file=Path(folder)/"观测 数据.sqlite3"
    record={"species":"游隼","count":3,"at":"2024-03-01T00:30:00.125+08:00"}
    for turn in (1,2):
        proc=subprocess.Popen([demo, "serve", file], cwd=folder, stdout=subprocess.PIPE,
                              stdin=subprocess.DEVNULL)
        try:
            assert select.select([proc.stdout],[],[],10)[0],"server startup timeout"
            url=proc.stdout.readline().decode().strip()
            m=re.fullmatch(r"http://127\.0\.0\.1:(\d+)/observations",url)
            assert m,url
            port=int(m[1])
            if turn==1:
                assert request("GET",b"",200)==[]
                request("HEAD",b"",405)
                request("GET",b"",404,"/unknown")
                request("POST",b"{",400)
                request("POST",record,415,kind="text/plain")
                for change in (dict(at="2023-02-29"), dict(count=-1), dict(count="5"),
                               dict(species="鹤 "),dict(species="123"), dict(at="yesterday")):
                    request("POST",dict(record,**change),422)
                assert request("POST",record,201)=={"saved":True}
                request("POST",dict(record,count=2),201)
                request("POST",dict(record,species="Wilson's Warbler",count=1),201)
            result=request("GET",b"",200)
            assert result==[{"species":name,"count":number,"latest":"2024-02-29T16:30:00.125Z"}
                           for name,number in [("Wilson's Warbler",1),("游隼",5)]],result
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=5)
            proc.stdout.close()
        with sqlite3.connect(file) as check:
            assert check.execute("pragma integrity_check").fetchone()==("ok",)
            assert check.execute("select count(*), sum(birds) from sightings").fetchone()==(3,6)
        check.close()
print("PASS: observations HTTP API, independent validation, SQL binding, invalid input rejection, UTC conversion and SQLite persistence across restart.")
