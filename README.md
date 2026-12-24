<div align="center">

# Containerised Three-Tier Applications on AWS

**Two applications, four containers, one highly available AWS infrastructure**

![AWS](https://img.shields.io/badge/AWS-Cloud-232F3E?style=for-the-badge)
![Docker](https://img.shields.io/badge/Docker-Containers-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![NGINX](https://img.shields.io/badge/NGINX-Web-009639?style=for-the-badge&logo=nginx&logoColor=white)
![Node.js](https://img.shields.io/badge/Node.js-18-339933?style=for-the-badge&logo=nodedotjs&logoColor=white)
![React](https://img.shields.io/badge/React-Frontend-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-API-000000?style=for-the-badge&logo=flask&logoColor=white)
![Aurora](https://img.shields.io/badge/Aurora-MySQL-527FFF?style=for-the-badge&logo=mysql&logoColor=white)

[Architecture](#architecture) • [Infrastructure](#infrastructure-walkthrough) • [Docker](#docker) • [Deployment](#deploying-it-yourself) • [Troubleshooting](#troubleshooting)

</div>

---

## Overview

This project runs two different applications as Docker containers on one AWS infrastructure:

- a **Node.js / React** transaction app
- **InfraWatch**, a **Python / Flask** server monitoring dashboard

I first built them as two separate projects, one on AWS and one on Azure, each installed by hand on its servers. Here I containerised both and moved them onto shared AWS infrastructure. Docker packages each application with its own runtime and libraries, so Node.js and Python run side by side on the same server without conflicting, and a new server can be set up by a script.

### Highlights

- A custom VPC with public and private subnets in two Availability Zones
- Layered security groups and private servers managed without SSH
- Amazon Aurora MySQL shared by two applications
- Docker images for four services
- Self-configuring servers with Launch Templates and Auto Scaling
- Public and internal load balancing with health checks

## Architecture

```mermaid
flowchart TB
    U(["Users"]) -->|"HTTP 80 / 8080"| PALB["web-public-alb<br/>Internet-facing"]

    subgraph VPC["docker-ex-vpc (two Availability Zones)"]
        subgraph WEB["Public subnets: web-tier-asg"]
            W["Web servers<br/>node-web :80<br/>infrawatch-web :8080"]
        end
        IALB["app-internal-alb<br/>Internal, 80 / 5000"]
        subgraph APP["Private subnets: app-tier-asg"]
            A["App servers<br/>node-app :4000<br/>infrawatch :5000"]
        end
        subgraph DATA["Private database subnets"]
            DB[("Aurora MySQL<br/>writer + reader")]
        end
    end

    PALB --> W
    W -->|"/api/"| IALB
    IALB --> A
    A -->|"3306"| DB
```

| Tier | Job | In this project |
|---|---|---|
| **Web** (presentation) | Shows pages to the user and forwards requests | NGINX serving React and the InfraWatch dashboard |
| **App** (logic) | Processes requests and applies the rules | Node.js and Flask APIs |
| **Database** (data) | Stores information permanently | Aurora MySQL |

A three-tier architecture splits an application into three layers that run separately and each do one job. This improves security, because users can reach only the web tier's load balancer. It also allows each tier to be scaled, updated or repaired on its own.

### Before and after

In my original projects, each application was installed directly on its servers: install the runtime and libraries, edit configuration files and start the process with PM2 or systemd. Repeating this on every new server is slow, and one missed step breaks the server.

| Area | Before | With this project |
|---|---|---|
| Installation | Manual commands on each server | Startup script runs automatically |
| Software on the server | Node.js, Python, NGINX and libraries | Docker and Git |
| Process management | PM2 or systemd | Docker restart policy |
| Infrastructure | Separate for each project | One shared setup |
| New server | Configured by hand | Created by Auto Scaling |

### How it works from start to finish

1. The code and Dockerfiles are kept on GitHub.
2. The startup scripts are pasted into the **User data** field of two EC2 Launch Templates (a saved server configuration: operating system, instance type, security group, IAM role and script).
3. When an Auto Scaling group needs a server, it launches one from the template.
4. On first boot, the script installs Docker and Git, downloads the code, builds the images **on that server** and starts the containers.
5. Once the health check passes, the load balancer sends it traffic.

To release a code change, push to GitHub, then start an **instance refresh** so new servers build the latest version.

## Infrastructure walkthrough

### 1. Network

All resources run inside a custom VPC, `docker-ex-vpc`, split into six subnets across `ap-southeast-2a` and `ap-southeast-2b`, so each tier exists in both zones.

| Subnet type | Zone 2a | Zone 2b | Internet access |
|---|---|---|---|
| Public web | `10.0.10.0/24` | `10.0.20.0/24` | In and out through the Internet Gateway |
| Private app | `10.0.30.0/24` | `10.0.40.0/24` | Outbound only, through NAT |
| Private database | `10.0.50.0/24` | `10.0.60.0/24` | None required |

- Route tables control where each subnet's traffic can go.
- Two NAT Gateways let private app servers download Docker, code and libraries without accepting connections from the internet.

![VPC resource map](screenshots/01-vpc.png)

### 2. Security groups

A security group is a firewall attached to a resource. I created one for each layer, and each rule names the **security group** of the previous layer as its source instead of an IP address. This keeps the rules valid when Auto Scaling replaces servers.

| Security group | Attached to | Inbound ports | Allowed source |
|---|---|---|---|
| `internet-facing-lb-sg` | Public load balancer | 80, 8080 | Anywhere (`0.0.0.0/0`) |
| `web-tier-sg` | Web servers | 80, 8080 | `internet-facing-lb-sg` |
| `internal-lb-sg` | Internal load balancer | 80, 5000 | `web-tier-sg` |
| `app-tier-sg` | App servers | 4000, 5000 | `internal-lb-sg` |
| `DB-sg` | Aurora cluster | 3306 | `app-tier-sg` |

Only the public load balancer is open to users, and the database accepts connections from app servers only.

![Security groups](screenshots/02-security-groups.png)

### 3. Database

Data is stored in an **Amazon Aurora MySQL** cluster with one writer and one reader instance. Keeping the database outside the application servers means servers can be deleted and recreated without losing data.

- One cluster holds two databases, `webappdb` and `infrawatch`, so the applications stay separate.
- Each app container creates its own tables at startup if they do not exist.
- Database credentials reach the containers as environment variables and are not stored in this repository.

![Aurora cluster](screenshots/03-aurora.png)

### 4. Servers

The web and app tiers run on separate EC2 instances. Docker is the only platform software they need, so Node.js and Python are never installed on the server itself.

| Setting | Web servers | App servers |
|---|---|---|
| Operating system | Amazon Linux 2023 | Amazon Linux 2023 |
| Instance type | `t2.small` (1 vCPU, 2 GiB) | `t2.small` (1 vCPU, 2 GiB) |
| Storage | 8 GiB gp3 EBS root volume | 8 GiB gp3 EBS root volume |
| Subnet | Public web | Private app |
| Public IP | Yes | No |
| Security group | `web-tier-sg` | `app-tier-sg` |
| Key pair | None | None |

**Why only web servers have a public IP:** a server in a public subnet needs one to reach the internet through the Internet Gateway, and its security group still allows web traffic only from the public load balancer. An app server has no public IP, so it cannot be reached from the internet. For downloads it goes out through a NAT Gateway.

**Connecting without SSH:** I use **AWS Systems Manager Session Manager**, which works for private servers too. No port 22, key pair or bastion host is needed. The instance needs outbound internet access and an IAM role that allows Systems Manager (for example `AmazonSSMManagedInstanceCore`). Open **EC2 → Instances**, select the server, choose **Connect → Session Manager → Connect**, then run:

```bash
sudo -su ec2-user
sudo docker ps
```

![EC2 instances](screenshots/04-instances.png)

### 5. Auto Scaling

Each tier has an Auto Scaling group (`web-tier-asg` and `app-tier-asg`) that keeps at least **2** servers running and can grow to **4**. Servers are created from a **Launch Template** that includes a startup script, so no manual commands are needed. If a server fails its health check, the group replaces it.

![Auto Scaling groups](screenshots/05-asg.png)

### 6. Load balancers

| Load balancer | Type | Listeners | Purpose |
|---|---|---|---|
| `web-public-alb` | Internet-facing | 80, 8080 | Entry point for users |
| `app-internal-alb` | Internal | 80, 5000 | Passes API calls from web to app tier |

The internal load balancer means the web tier needs only one address for the app tier, even though app servers and their IP addresses change.

![Load balancers](screenshots/06-load-balancers.png)

### 7. Target groups and health checks

The load balancer regularly calls `/health` on each server and sends traffic only to those that answer. Both applications share the same servers but have separate target groups, so each is checked on its own port.

| Target group | Port | Serves | Reached through |
|---|---|---|---|
| `infrawatch-tg` | 5000 | Flask API (app servers) | Internal load balancer |
| `node-tg` | 4000 | Node.js API (app servers) | Internal load balancer |
| `web-infra-tg` | 8080 | InfraWatch frontend (web servers) | Public load balancer |
| `web-node-tg` | 80 | React frontend (web servers) | Public load balancer |

**`infrawatch-tg`:** both app servers are healthy on port 5000.

![infrawatch-tg](screenshots/07-1healthy-targets.png)

**`node-tg`:** both app servers are healthy on port 4000.

![node-tg](screenshots/07-2healthy-targets.png)

**`web-infra-tg`:** both web servers are healthy on port 8080.

![web-infra-tg](screenshots/07-3healthy-targets.png)

**`web-node-tg`:** both web servers are healthy on port 80.

![web-node-tg](screenshots/07-4healthy-targets.png)

## Docker

Docker packages an application with everything it needs to run. A **Dockerfile** holds the build steps, an **image** is the finished package, and a **container** is a running copy of an image. A container shares the server's operating system kernel, so it is much lighter than a virtual machine and starts quickly.

### Benefits here

- **Isolation:** Node.js 18 and Python 3.12 run on one server without affecting each other.
- **Consistency:** every server builds from the same Dockerfile. Library versions can still differ where they are not pinned.
- **Simple servers:** only Docker and Git are needed. Changing a runtime version means editing one line.
- **Better use of resources:** two applications share the same servers and load balancers.
- **Recovery:** `--restart always` restarts a stopped container, and Auto Scaling replaces a failed server.
- **Smaller frontend image:** the multi-stage React build leaves Node.js and build tools out of the final image.

The trade-off is that both applications share a server's CPU and memory, so heavy load on one can slow the other.

### Running containers

An app server (left) and a web server (right), each running one container per application.

![docker ps on app and web servers](screenshots/08-docker-ps.png)

### Dockerfiles

| Service | Image | Dockerfile |
|---|---|---|
| Node.js API | `node-app` | `node-app/application-code/app-tier/Dockerfile` |
| React frontend | `node-web` | `node-app/application-code/Dockerfile` |
| Flask API | `infrawatch` | `infrawatch/Dockerfile` |
| InfraWatch frontend | `infrawatch-web` | `infrawatch/web-tier/Dockerfile` |

<details>
<summary><b>Node.js API</b>: installs libraries, reads database settings from environment variables, creates the table, starts the API</summary>

```dockerfile
FROM node:18-bookworm-slim
RUN apt-get update && apt-get install -y default-mysql-client
WORKDIR /app
COPY package*.json ./
RUN npm install --omit=dev
COPY . .
RUN echo "module.exports = { DB_HOST: process.env.DB_HOST, DB_USER: process.env.DB_USER, DB_PWD: process.env.DB_PASSWORD, DB_DATABASE: 'webappdb' };" > DbConfig.js
EXPOSE 4000
CMD MYSQL_PWD="$DB_PASSWORD" mysql -h "$DB_HOST" -u "$DB_USER" -e "CREATE DATABASE IF NOT EXISTS webappdb; CREATE TABLE IF NOT EXISTS webappdb.transactions (id INT AUTO_INCREMENT PRIMARY KEY, amount DECIMAL(10,2), description VARCHAR(100));" && exec node index.js
```

</details>

<details>
<summary><b>React frontend</b>: multi-stage build, only the built files go into NGINX</summary>

```dockerfile
FROM node:18-bookworm-slim AS build
WORKDIR /app
COPY web-tier/ .
RUN npm install && npm run build

FROM nginx:alpine
RUN rm /etc/nginx/conf.d/default.conf
COPY nginx.conf /etc/nginx/nginx.conf
COPY --from=build /app/build /usr/share/nginx/html
```

</details>

<details>
<summary><b>Flask API</b>: installs libraries, applies the database schema, starts Gunicorn</summary>

```dockerfile
FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y default-mysql-client
WORKDIR /app
COPY app-tier/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app-tier/ .
COPY database/schema.sql .
EXPOSE 5000
CMD MYSQL_PWD="$DB_PASSWORD" mysql -h "$DB_HOST" -u "$DB_USER" < schema.sql && exec gunicorn --workers 1 --threads 8 --bind 0.0.0.0:5000 app:app
```

</details>

<details>
<summary><b>InfraWatch frontend</b>: plain HTML, CSS and JavaScript, so there is no build step</summary>

```dockerfile
FROM nginx:alpine
COPY index.html styles.css app.js /usr/share/nginx/html/
COPY infrawatch.conf /etc/nginx/conf.d/default.conf
```

</details>

## The applications

### Node.js transaction app

Opened through the public load balancer. The database demo page adds and lists transactions (amount and description). The records are stored in Aurora, which confirms that browser, web tier, app tier and database work together.

![Node.js application](screenshots/09-node-app.png)

### InfraWatch dashboard

Opened on port **8080** of the same load balancer. Every 15 seconds each app container records CPU, memory, disk and load in the database, and the dashboard displays them.

- The header shows which web server and app server answered the request.
- Offline entries are servers that were replaced or terminated.
- The IP shown is the container's address, because the collector runs inside a container.
- The Zone column is empty, because the collector reads zone details from the Azure metadata service.

![InfraWatch dashboard](screenshots/10-infrawatch.png)

## Repository structure

```text
docker-three-tier-aws/
├── node-app/application-code/   React frontend, Node.js API, nginx.conf, Dockerfiles
├── infrawatch/                  Flask API, dashboard, database schema, Dockerfiles
├── scripts/                     User data for app and web servers
└── screenshots/                 AWS console and application screenshots
```

## Deploying it yourself

### Prerequisites

- An AWS account with permission to create VPC, EC2, load balancer, Auto Scaling, RDS and IAM resources
- A GitHub account to host the code, and Git on your computer
- Basic knowledge of Linux, Docker and AWS networking

### Steps

1. Fork this repository and set `GITHUB_USER` in both scripts to your username.
2. Create the VPC, subnets, Internet Gateway, NAT Gateways, route tables and security groups.
3. Create the Aurora MySQL cluster in the database subnets with `DB-sg`.
4. Create the app Launch Template with `scripts/app-userdata.sh`, and set your database endpoint, user and password there (never commit the password).
5. Create the target groups, the internal load balancer and the app Auto Scaling group.
6. Put the internal load balancer DNS name in `node-app/application-code/nginx.conf` and `infrawatch/web-tier/infrawatch.conf`, then push.
7. Create the web Launch Template with `scripts/web-userdata.sh`, then the public load balancer and web Auto Scaling group.

<details>
<summary><b>App server startup script</b> (<code>scripts/app-userdata.sh</code>)</summary>

```bash
#!/bin/bash
GITHUB_USER="vishmi664t"
cat > /root/app.env <<'ENV'
DB_HOST=<RDS-ENDPOINT>
DB_USER=<DB-USER>
DB_PASSWORD=<DB-PASSWORD>
ENV

yum install -y docker git
systemctl enable --now docker
cd /opt
git clone https://github.com/$GITHUB_USER/docker-three-tier-aws.git
cd docker-three-tier-aws

docker build -t node-app node-app/application-code/app-tier
docker build -t infrawatch infrawatch

docker run -d --name node-app --restart always -p 4000:4000 --env-file /root/app.env node-app
docker run -d --name infrawatch --restart always --hostname $(hostname) -p 5000:5000 --env-file /root/app.env infrawatch
```

</details>

<details>
<summary><b>Web server startup script</b> (<code>scripts/web-userdata.sh</code>)</summary>

```bash
#!/bin/bash
GITHUB_USER="vishmi664t"

yum install -y docker git
systemctl enable --now docker
cd /opt
git clone https://github.com/$GITHUB_USER/docker-three-tier-aws.git
cd docker-three-tier-aws

docker build -t node-web node-app/application-code
docker build -t infrawatch-web infrawatch/web-tier

docker run -d --name node-web --restart always -p 80:80 node-web
docker run -d --name infrawatch-web --restart always --hostname $(hostname) -p 8080:8080 infrawatch-web
```

</details>

### Verifying the deployment

On an app server:

```bash
sudo docker ps
curl localhost:4000/health
curl localhost:5000/health/db
```

On a web server:

```bash
curl localhost/api/transaction
curl localhost:8080/api/fleet
```

If something fails, check the startup log and container logs:

```bash
sudo tail -30 /var/log/cloud-init-output.log
sudo docker logs --tail 20 <container-name>
```

## Troubleshooting

| Problem | Cause | Fix |
|---|---|---|
| Targets unhealthy, database connection timed out | New servers did not have `app-tier-sg` | Added it in a new Launch Template version and replaced the servers |
| Docker build failed: Dockerfile not found | The web Dockerfiles were not yet in the repository | Added them in the correct folders |

## Possible improvements

- HTTPS on the public load balancer
- Parameterised SQL queries in the Node.js API to prevent SQL injection
- Connect the apps to the Aurora cluster endpoint so they follow a database failover
- Database password in AWS Secrets Manager instead of user data
- Login for the InfraWatch dashboard
- A CI/CD pipeline that builds images and pushes them to Amazon ECR

## Cleaning up

Delete resources in this order to stop charges: Auto Scaling groups, load balancers, target groups, Aurora instances and cluster, NAT Gateways, Elastic IPs, then the VPC.

## Credit

The Node.js app is based on the AWS three-tier architecture workshop.
