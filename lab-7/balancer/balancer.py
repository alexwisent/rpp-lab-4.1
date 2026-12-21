"""Балансировщик нагрузки на Flask (раздел III).

Переменные окружения:
  PORT             порт балансировщика (8000)
  INSTANCES        начальный пул: host:port через запятую
  HEALTH_INTERVAL  период проверки /health, секунд (5)
  HEALTH_TIMEOUT   таймаут проверки, секунд (1)
  PROXY_TIMEOUT    таймаут перенаправленного запроса, секунд (10)
"""
import logging
import os
import threading
from dataclasses import asdict, dataclass

import requests
from flask import Flask, Response, jsonify, request

PORT = int(os.getenv("PORT", "8000"))
INSTANCES = os.getenv("INSTANCES", "localhost:5001,localhost:5002,localhost:5003")
HEALTH_INTERVAL = float(os.getenv("HEALTH_INTERVAL", "5"))
HEALTH_TIMEOUT = float(os.getenv("HEALTH_TIMEOUT", "1"))
PROXY_TIMEOUT = float(os.getenv("PROXY_TIMEOUT", "10"))

# Заголовки соединения не передаются дальше (RFC 9110, раздел 7.6.1).
HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade", "content-length",
    "content-encoding", "host",
}

logging.basicConfig(level=logging.INFO, format="%(asctime)s [balancer] %(levelname)s %(message)s")
log = logging.getLogger("balancer")


@dataclass
class Instance:
    host: str
    port: int
    healthy: bool = True  # до первой проверки считаем доступным

    @property
    def address(self) -> str:
        return f"{self.host}:{self.port}"

    @property
    def url(self) -> str:
        return f"http://{self.address}"


class Pool:
    """Пул экземпляров и выбор экземпляра по Round Robin: i = n mod k."""

    def __init__(self, addresses: list[str] | None = None) -> None:
        self._lock = threading.Lock()
        self._instances: list[Instance] = []
        self._n = 0  # порядковый номер запроса
        for address in addresses or []:
            host, port = parse_address(address)
            self.add(host, port)

    def add(self, host: str, port: int) -> Instance | None:
        with self._lock:
            if any(i.host == host and i.port == port for i in self._instances):
                return None
            instance = Instance(host, port)
            self._instances.append(instance)
            return instance

    def remove(self, host: str, port: int) -> bool:
        with self._lock:
            before = len(self._instances)
            self._instances = [
                i for i in self._instances if not (i.host == host and i.port == port)
            ]
            return len(self._instances) < before

    def snapshot(self) -> list[Instance]:
        with self._lock:
            return list(self._instances)

    def active(self) -> list[Instance]:
        with self._lock:
            return [i for i in self._instances if i.healthy]

    def next(self) -> Instance | None:
        with self._lock:
            active = [i for i in self._instances if i.healthy]
            if not active:
                return None
            instance = active[self._n % len(active)]
            self._n += 1
            return instance

    def set_health(self, instance: Instance, healthy: bool) -> None:
        with self._lock:
            if instance.healthy != healthy:
                state = "возвращён в активный пул" if healthy else "исключён из активного пула"
                log.warning("Экземпляр %s %s", instance.address, state)
            instance.healthy = healthy


def parse_address(address: str) -> tuple[str, int]:
    host, _, port = address.strip().rpartition(":")
    if not host or not port.isdigit():
        raise ValueError(f"Адрес должен иметь вид host:port, получено {address!r}")
    return host, int(port)


def check(instance: Instance) -> bool:
    try:
        return requests.get(f"{instance.url}/health", timeout=HEALTH_TIMEOUT).status_code == 200
    except requests.RequestException:
        return False


def check_all(pool: Pool) -> None:
    for instance in pool.snapshot():
        pool.set_health(instance, check(instance))


def health_loop(pool: Pool, stop: threading.Event) -> None:
    while not stop.is_set():
        check_all(pool)
        stop.wait(HEALTH_INTERVAL)


def create_app(pool: Pool) -> Flask:
    app = Flask(__name__)
    app.json.ensure_ascii = False

    @app.get("/instances")
    def list_instances():
        return jsonify(
            [
                {**asdict(i), "address": i.address,
                 "state": "доступен" if i.healthy else "недоступен"}
                for i in pool.snapshot()
            ]
        )

    @app.post("/instances")
    def add_instance():
        data = request.get_json(silent=True) or request.form
        host = data.get("host")
        port = data.get("port")
        if not host or not str(port).isdigit():
            return jsonify(error="Нужны параметры host и port"), 400
        instance = pool.add(host, int(port))
        if instance is None:
            return jsonify(error=f"Экземпляр {host}:{port} уже в пуле"), 409
        pool.set_health(instance, check(instance))  # сразу проверяем новый экземпляр
        log.info("Экземпляр %s добавлен в пул", instance.address)
        return jsonify(asdict(instance)), 201

    @app.delete("/instances/<address>")
    def delete_instance(address: str):
        try:
            host, port = parse_address(address)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        if not pool.remove(host, port):
            return jsonify(error=f"Экземпляра {address} нет в пуле"), 404
        log.info("Экземпляр %s удалён из пула", address)
        return "", 204

    @app.route("/", defaults={"path": ""}, methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    @app.route("/<path:path>", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def proxy(path: str):
        instance = pool.next()
        if instance is None:
            return jsonify(error="Нет доступных экземпляров"), 503
        try:
            upstream = requests.request(
                request.method,
                f"{instance.url}/{path}",
                params=request.args,
                data=request.get_data(),
                headers={k: v for k, v in request.headers if k.lower() not in HOP_BY_HOP},
                timeout=PROXY_TIMEOUT,
            )
        except requests.RequestException as exc:
            log.error("Экземпляр %s не ответил: %s", instance.address, exc)
            return jsonify(error=f"Экземпляр {instance.address} не ответил"), 502
        headers = [(k, v) for k, v in upstream.headers.items() if k.lower() not in HOP_BY_HOP]
        headers.append(("X-Upstream", instance.address))
        return Response(upstream.content, status=upstream.status_code, headers=headers)

    return app


pool = Pool([a for a in INSTANCES.split(",") if a.strip()])
app = create_app(pool)


if __name__ == "__main__":
    threading.Thread(target=health_loop, args=(pool, threading.Event()), daemon=True).start()
    log.info("Балансировщик на порту %d, пул: %s", PORT, [i.address for i in pool.snapshot()])
    # debug=False: без перезагрузчика кода, иначе фоновых потоков проверки было бы два
    app.run(host="0.0.0.0", port=PORT, debug=False, threaded=True)
