# InfraWatch — Fleet Monitoring Dashboard (three-tier on Azure)

<p align="center">
  <img src="docs/demo/infrawatch-architecture.gif" alt="InfraWatch architecture animation: request flow through NSGs, load balancers, web tier, app tier and MySQL" width="880">
</p>

<p align="center">
  <img alt="Azure" src="https://img.shields.io/badge/Cloud-Microsoft%20Azure-0078D4?logo=microsoftazure&logoColor=white">
  <img alt="Python" src="https://img.shields.io/badge/Python-Flask-3776AB?logo=python&logoColor=white">
  <img alt="NGINX" src="https://img.shields.io/badge/Web-NGINX-009639?logo=nginx&logoColor=white">
  <img alt="MySQL" src="https://img.shields.io/badge/DB-Azure%20MySQL-4479A1?logo=mysql&logoColor=white">
  <img alt="Ubuntu" src="https://img.shields.io/badge/OS-Ubuntu%20Linux-E95420?logo=ubuntu&logoColor=white">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-green">
</p>

<p align="center">
  <a href="docs/demo/infrawatch-architecture.mp4">▶ Watch the architecture animation (53 s)</a> ·
  <a href="docs/architecture-animation.html">Interactive version</a> ·
  <a href="docs/lessons-learned.md">What broke and what I learned</a>
</p>

<!-- After you upload a screenshot of the live dashboard as docs/images/dashboard.png, remove this comment line and the next one:
![InfraWatch dashboard](docs/images/dashboard.png)
-->

A small monitoring system in the spirit of Grafana / Datadog. Every app server measures itself
(CPU, memory, disk, load, top processes), stores the numbers in MySQL, raises alerts when a rule is
broken, and a web dashboard shows the whole fleet live.

It is built to be **deployed**, not just run: the app tier is a Python service, the web tier is NGINX,
the data lives in a managed MySQL, and both tiers sit behind load balancers in a VM Scale Set. When you
scale the app tier to 2 VMs, the dashboard shows 2 servers (each with its own Availability Zone).

```
 Browser
    │  http (80)
    ▼
┌───────────────────┐   public IP
│ Public Load       │
│ Balancer          │
└─────────┬─────────┘
          ▼
┌───────────────────┐   web-subnet   10.0.1.0/24
│ Web tier          │   NGINX serves the dashboard (HTML/CSS/JS)
│ VM Scale Set      │   and forwards /api/ to the internal LB
│ (Zone 1, Zone 2)  │
└─────────┬─────────┘
          ▼  private frontend IP, e.g. 10.0.2.10 :80
┌───────────────────┐
│ Internal Load     │
│ Balancer          │
└─────────┬─────────┘
          ▼  :4000
┌───────────────────┐   app-subnet   10.0.2.0/24
│ App tier          │   Flask + gunicorn (Python)
│ VM Scale Set      │   + a collector thread that samples the VM every 15 s
│ (Zone 1, Zone 2)  │
└─────────┬─────────┘
          ▼  :3306 (TLS)
┌───────────────────┐   db-subnet    10.0.3.0/24 (delegated)
│ Azure Database    │
│ for MySQL Flexible│
└───────────────────┘
```

## What it demonstrates

| Area | Where you can see it |
|---|---|
| Linux administration | systemd service, non-root service user, env file with 640 permissions, journalctl logs, NGINX config |
| Networking | VNet, 3 subnets, NSGs per tier, NAT Gateway for outbound, private DB access |
| High availability | VMSS spread across zones, internal + public load balancers, health probes |
| Python backend | Flask REST API, background worker thread, psutil, PyMySQL, input validation |
| Databases | relational schema with foreign keys, indexes, retention clean-up, TLS connection |
| Observability | live metrics, alert rules, alert cool-down, per-server process list |

## Folder structure

```
infrawatch/
├── database/schema.sql            tables + starter alert rules (safe to re-run)
├── app-tier/
│   ├── app.py                     Flask API
│   ├── collector.py               background metric collector + alert engine
│   ├── db.py, config.py           MySQL helper, settings from environment variables
│   ├── requirements.txt
│   ├── infrawatch.service         systemd unit
│   └── infrawatch.env.example     copy to /etc/infrawatch.env
└── web-tier/
    ├── index.html, styles.css, app.js   the dashboard (no build step needed)
    └── infrawatch.conf                   NGINX site config
```

## Deploy on Azure (same order as the AWS project)

OS used below: **Ubuntu Server 22.04 or 24.04 LTS**. Region with Availability Zones, e.g. Central India.

### 0. Network
1. Resource Group, then VNet `10.0.0.0/16` with subnets `web-subnet 10.0.1.0/24`, `app-subnet 10.0.2.0/24`, `db-subnet 10.0.3.0/24`.
2. NSGs attached to the subnets: web allows 80 from Internet; app allows 4000 from `10.0.1.0/24`; db allows 3306 from `10.0.2.0/24`.
   Keep the default rule that lets `AzureLoadBalancer` reach your VMs (health probes need it).
3. One **NAT Gateway** attached to both `web-subnet` and `app-subnet`. The VMs have no public IP and need outbound internet for `apt` and `git`.

### 1. Database
Azure Database for MySQL **Flexible Server**, private access (VNet integration) in `db-subnet`.
Pick an admin name such as `dbadmin` (Azure rejects names like `admin` and `root`). Remember the server name:
`<name>.mysql.database.azure.com`.

### 2. App tier VM (no public IP, `app-subnet`, Zone 1)
```bash
sudo apt update
sudo apt install -y python3-venv python3-pip mysql-client git
git clone https://github.com/<your-user>/infrawatch.git /tmp/infrawatch

# create the tables (will ask for the DB admin password)
mysql -h <server>.mysql.database.azure.com -u dbadmin -p --ssl-mode=REQUIRED < /tmp/infrawatch/database/schema.sql

# install the app
sudo useradd --system --home /opt/infrawatch --shell /usr/sbin/nologin infrawatch
sudo mkdir -p /opt/infrawatch
sudo cp -r /tmp/infrawatch/app-tier /opt/infrawatch/
sudo python3 -m venv /opt/infrawatch/venv
sudo /opt/infrawatch/venv/bin/pip install -r /opt/infrawatch/app-tier/requirements.txt

# configuration (database address and password)
sudo cp /opt/infrawatch/app-tier/infrawatch.env.example /etc/infrawatch.env
sudo nano /etc/infrawatch.env
sudo chown root:infrawatch /etc/infrawatch.env
sudo chmod 640 /etc/infrawatch.env

# run it as a service
sudo cp /opt/infrawatch/app-tier/infrawatch.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now infrawatch
```
Check it:
```bash
systemctl status infrawatch --no-pager
curl localhost:4000/health          # This is the health check
curl localhost:4000/health/db       # {"status":"ok",...}   <- proves VM -> MySQL works
curl localhost:4000/api/fleet       # after ~20 s this VM appears with live numbers
```

### 3. App tier: image, internal load balancer, scale set
1. Capture the VM into an image (Compute Gallery), the same way you did before.
2. Create an **Internal Standard Load Balancer** in `app-subnet` with a **static** frontend IP (for example `10.0.2.10`),
   health probe HTTP `/health` on port 4000, rule frontend port 80 to backend port 4000.
3. Create the VM Scale Set from the image: zones 1 and 2, 2 instances, attached to that load balancer's backend pool.

### 4. Web tier VM (`web-subnet`, Zone 1)
```bash
sudo apt update
sudo apt install -y nginx git
git clone https://github.com/<your-user>/infrawatch.git /tmp/infrawatch

sudo mkdir -p /var/www/infrawatch
sudo cp /tmp/infrawatch/web-tier/index.html /tmp/infrawatch/web-tier/styles.css /tmp/infrawatch/web-tier/app.js /var/www/infrawatch/

sudo cp /tmp/infrawatch/web-tier/infrawatch.conf /etc/nginx/conf.d/infrawatch.conf
sudo sed -i 's/APP_LB_IP/10.0.2.10/' /etc/nginx/conf.d/infrawatch.conf     # your internal LB IP
sudo rm -f /etc/nginx/sites-enabled/default

sudo nginx -t
sudo systemctl restart nginx
sudo systemctl enable nginx
```
Check the whole chain from this VM:
```bash
curl localhost/health                # web tier ok
curl localhost/api/fleet             # web -> internal LB -> app -> MySQL
```

### 5. Web tier: image, public load balancer, scale set
Image the VM, create a **public Standard Load Balancer** (health probe HTTP `/health` port 80, rule 80 to 80),
and a scale set across zones 1 and 2 attached to it. Open the load balancer's public IP in a browser.

## Demo script (for interviews)

1. Open the dashboard. Point at the two chips in the header: `web <name> → app <name>`. Refresh a few times
   and the names change: that is the load balancer spreading requests.
2. On an app VM run `sudo apt install -y stress-ng && stress-ng --cpu 0 --timeout 180s`.
   Within about 30 seconds the CPU bar turns red and a **High CPU** alert appears.
3. Stop one app VM from the portal. Its row turns grey ("offline"), the site keeps working from the other zone.
4. Add your own alert rule from the dashboard (for example memory above 60) and show it firing.
5. Show `journalctl -u infrawatch -f` and explain what systemd gives you compared with PM2.

## Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` | `127.0.0.1`, 3306, —, —, `infrawatch` | database connection |
| `DB_SSL` | `true` | encrypt the DB connection (Azure MySQL requires it) |
| `COLLECT_INTERVAL` | 15 | seconds between samples |
| `ALERT_COOLDOWN_MIN` | 10 | minimum minutes before the same alert repeats for a server |
| `RETENTION_HOURS` | 24 | metrics older than this are deleted |

## Troubleshooting

| Symptom | Check |
|---|---|
| Dashboard banner "Cannot reach the API" | On the web VM run `curl localhost/api/fleet`. 502/504 means wrong `APP_LB_IP`, app NSG not allowing `10.0.1.0/24` on 4000, or the app service is down |
| `/health/db` returns 503 | `journalctl -u infrawatch -n 50`: wrong `DB_HOST`/password, db NSG, or `DB_SSL=false` against a server that requires TLS |
| A server shows "offline" | its collector cannot write to the DB, same journalctl check on that VM |
| Load balancer shows backends unhealthy | the NSG blocks `AzureLoadBalancer`, or the probe port/path is wrong (app: 4000 `/health`, web: 80 `/health`) |
| Charts are empty boxes | the browser cannot load Chart.js from cdnjs; tables still work |
| `apt` / `git` hang on a VM | no outbound path: attach the NAT Gateway to that subnet |
| Public IP times out although NGINX is healthy | A Standard Load Balancer is closed by default. Attach the web NSG to the web subnet and allow TCP 80 from the `Internet` tag (and the `AzureLoadBalancer` tag for the probe) |
| Everything looks healthy but the app is unreachable through the LB | Compare the **LB rule's backend port** with the app port (4000 for the app tier, 80 for the web tier), not only the probe port |
| The original VM will not start after you captured its image | Capturing an image **generalizes** the VM; it can never be started again. Delete it and work from the scale set |
| Bastion shows "Connection Error" for a scale set VM | Use the same authentication type the scale set was created with (password vs SSH key) and open Bastion from the **instance** page |
| Scale set creation fails with a vCPU quota error | Pick a smaller size or another VM family, or request more quota |
| App VM times out connecting to MySQL on 3306 | Check that the NSGs are attached to the right subnets and that rule source ranges match your **real** subnet CIDRs. Use Network Watcher → IP flow verify |

## Known limitations (and what to improve next)

* **No login.** Anyone who can reach the dashboard can change alert rules. Next step: authentication (Entra ID / JWT).
* **DB password sits in `/etc/infrawatch.env`.** Fine for a lab; production would use Key Vault with a Managed Identity.
* **TLS certificate is not verified** by the app (the connection is encrypted). Load the provider CA bundle to verify it.
* **HTTP only.** Add HTTPS with Application Gateway or a certificate on NGINX.
* **Only app-tier VMs report metrics.** Web VMs could run the same collector.
* **Pure MySQL time series.** Fine for a handful of servers; a real fleet would use a time-series database.

## AWS to Azure cheat sheet

| Azure | AWS equivalent |
|---|---|
| Resource Group | (no direct equivalent, a folder for the project) |
| VNet and subnets | VPC and subnets |
| NSG | Security Group |
| Backend Pool | Target Group |
| VM Scale Set (VMSS) | Auto Scaling Group |
| Compute Gallery image | AMI |
| Standard Load Balancer (public / internal) | Internet-facing / internal load balancer |
| NAT Gateway | NAT Gateway |
| Azure Bastion | Session Manager |
| Azure Database for MySQL Flexible Server | RDS / Aurora MySQL |

## Documentation

* [Lessons learned](docs/lessons-learned.md): every problem I hit during the deployment, how I debugged it, and the commands I used.
* [Architecture animation](docs/architecture-animation.html): open in a browser, shows how a request travels through every NSG and load balancer.

## Author

Built and deployed by **Vishmit Rawat** as a hands-on Azure and Linux project.
Connect with me on https://www.linkedin.com/in/vishmit-rawat-873204282/
## License

MIT. See [LICENSE](LICENSE).
