# Status Hub Web

A PC web interface for saving authorized public Instagram and YouTube media as MP4, MP3 or M4A. Use only with content you own or have permission to save. Availability depends on source formats and platform access. Some platforms block data center IPs.

## Windows

Install Python 3.11+ and Node.js 22. In the project directory run

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
& ".\Start Status Hub.cmd"
```

Local mode binds to 127.0.0.1 on port 8765 and saves to Downloads/Status Hub in your Windows profile.

## Private Docker hosting

Build and run one instance. For a local container test use

```sh
docker build -t status-hub-web .
docker run --rm -p 127.0.0.1:8080:8080 -e PUBLIC_ORIGIN=http://localhost:8080 status-hub-web
```

Open http://localhost:8080 using that exact hostname. For remote deployment set PUBLIC_ORIGIN to the exact HTTPS origin visitors use, including any nonstandard port. PORT defaults to 8080. Serve at the domain root. Static hosting cannot run the backend.

Use an authenticated reverse proxy with TLS, request limits, long timeouts and response buffering disabled. Set STATUS_PASSWORD for HTTP Basic authentication with username madds. Render requires this variable and supplies RENDER_EXTERNAL_URL as the default origin. Use /healthz for health checks. Keep it private. Restrict outbound access to private networks at the host level and limit CPU, memory and temporary disk. Avoid logging download URLs.

The app accepts two simultaneous processing requests. Progress tracks server processing. Browser downloads handle the final transfer. Files are temporary and removed after a transfer attempt or after ten minutes unclaimed. Single-use links cannot resume. Keep one replica because files and tickets are local to the process. History stays in browser storage.
