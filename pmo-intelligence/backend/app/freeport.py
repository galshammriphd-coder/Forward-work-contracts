"""Print the first free local port from 8000 upward. Used by run.bat / run.sh so that a new copy of the
platform never hides behind an older copy that is still running on port 8000."""
import socket


def first_free(start: int = 8000, count: int = 20) -> int:
    for port in range(start, start + count):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return start


if __name__ == "__main__":
    print(first_free())
