"""Run the source-only mTLS fixture using standard unittest discovery."""
from pathlib import Path
import runpy

# This imports the fixture definitions only; running them creates disposable
# certificates in a TemporaryDirectory, never a service or listening socket.
_fixture = runpy.run_path(str(Path(__file__).resolve().parents[1] / "deploy" / "mtls-gateway-review" / "test_tls_fixture.py"))
ReviewGatewayTLS = _fixture["Tests"]
