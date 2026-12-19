# Wikipedia search (skeleton)

A local web page that searches English Wikipedia and keeps results for a day.

Start:   cd THIS_FOLDER && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
Run:     mkdir -p data && setsid nohup .venv/bin/python app.py > data/server.log 2>&1 < /dev/null &
Open:    http://127.0.0.1:5000
Stop:    kill $(cat data/server.pid)      (app.py writes its own PID there)
Files:   app.py (server and API), templates/index.html (the page), data/cache.db (cache), data/server.log
