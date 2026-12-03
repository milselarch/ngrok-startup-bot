import subprocess
import requests
import time

from result import Ok, Err, Result
from typing import List, Dict
from requests.exceptions import RequestException
from load_config import DEFAULT_SESSION_NAME


class NgrokNotRunningError(RuntimeError):
    pass


class NgrokManager(object):
    def __init__(
        self, session_name: str = DEFAULT_SESSION_NAME,
        config_path: str = ""
    ):
        self.session_name = session_name
        self.config_path = config_path
        self.process = None

    def load_is_running(self) -> bool:
        return (
            self.get_has_process() and
            self.load_is_ngrok_running() and
            self.check_if_session_running()
        )

    def get_has_process(self) -> bool:
        return self.process is not None

    @staticmethod
    def load_is_ngrok_running() -> bool:
        try:
            response = requests.get(
                "http://localhost:4040/api/endpoints", timeout=2
            )
            return response.status_code == 200
        except requests.exceptions.RequestException:
            return False

    def load_endpoints(self) -> Result[
        List[Dict], RequestException | NgrokNotRunningError
    ]:
        if not self.load_is_running():
            return Err(NgrokNotRunningError())

        try:
            response = requests.get(
                "http://localhost:4040/api/endpoints"
            )
            endpoints = response.json().get("endpoints", [])
            return Ok(endpoints)
        except RequestException as e:
            return Err(e)

    def check_if_session_running(self) -> bool:
        # Check if session already exists
        check_session = subprocess.run(
            ["tmux", "has-session", "-t", self.session_name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
        return check_session.returncode == 0

    def start_endpoints_in_tmux(self) -> Result[bool, None]:
        """
        Starts all Ngrok endpoints in a new tmux session.
        The tmux client process is kept in self.process.
        :return:
            Ok(True) - endpoint was already running
            Ok(False) - endpoint was started successfully
            Err(None) - failed to start endpoint
        """
        if self.load_is_running():
            return Ok(True)

        ngrok_cmd = "ngrok start --all"
        if self.config_path:
            ngrok_cmd += f" --config {self.config_path}"

        is_session_running = self.check_if_session_running()
        if is_session_running:
            # Kill existing session
            subprocess.run(
                ["tmux", "kill-session", "-t", self.session_name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )

        # Create a new tmux session with ngrok
        try:
            self.process = subprocess.Popen(
                [
                    "tmux", "new-session", "-d", "-s",
                    self.session_name, ngrok_cmd
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )

            return_code = self.process.wait(timeout=10)
        except Exception as e:
            print(f"Failed to start ngrok in tmux: {e}")
            self.process = None
            return Err(None)

        if return_code != 0:
            print(f"Failed to create tmux session (exit code {return_code})")
            self.process = None
            return Err(None)

        # Wait for ngrok to initialize
        for _ in range(20):
            if self.load_is_running():
                return Ok(False)

            time.sleep(0.5)

        print("ngrok did not become reachable after starting in tmux")
        return Err(None)

    def stop_endpoints(self) -> bool:
        """
        Stop all running Ngrok endpoints
        """
        was_process_running = self.load_is_running()

        try:
            # ngrok runs inside the tmux session, so kill the session
            subprocess.run(
                ["tmux", "kill-session", "-t", self.session_name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            if self.process is not None:
                self.process.wait(timeout=5)
                self.process = None

            assert not self.load_is_running()
        except Exception as e:
            print(f"Failed to stop ngrok: {e}")
            return False

        return was_process_running

    def restart_endpoints(self) -> Result[bool, None]:
        """
        Restart all Ngrok endpoints
        """
        self.stop_endpoints()
        time.sleep(1)
        return self.start_endpoints_in_tmux()

    def get_connection_details(
        self,
    ) -> Result[str, RequestException | NgrokNotRunningError]:
        """
        Return formatted details for active v3 endpoints.
        """
        endpoints_result = self.load_endpoints()

        if endpoints_result.is_err():
            return Err(endpoints_result.unwrap_err())

        endpoints = endpoints_result.unwrap()
        details = []

        for endpoint in endpoints:
            name = endpoint.get("name", "unknown")
            url = (
                endpoint.get("url")
                or endpoint.get("public_url")
                or endpoint.get("hostports")
                or "unknown"
            )

            upstream = endpoint.get("upstream", {})
            upstream_url = (
                upstream.get("url")
                if isinstance(upstream, dict)
                else upstream
            )

            if upstream_url:
                details.append(f"{name}: {url} -> {upstream_url}")
            else:
                details.append(f"{name}: {url}")

        return Ok("\n".join(details))
