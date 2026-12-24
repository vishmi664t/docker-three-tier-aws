What this project covers
A custom VPC with public and private subnets in two Availability Zones
Layered security groups and private servers managed without SSH
Amazon Aurora MySQL shared by two applications
Docker images for four services
Self-configuring servers with Launch Templates and Auto Scaling
Public and internal load balancing with health checks
Prerequisites
An AWS account with permission to create VPC, EC2, load balancer, Auto Scaling, RDS and IAM resources
A GitHub account to host the code, and Git on your computer
Basic knowledge of Linux, Docker and AWS networking
Repository structure
docker-three-tier-aws/
├── node-app/application-code/   React frontend, Node.js API, nginx.conf, Dockerfiles
├── infrawatch/                  Flask API, dashboard, database schema, Dockerfiles
├── scripts/                     user data for app and web servers
└── screenshots/
Understanding the project
What is a three-tier architecture?

A three-tier architecture splits an application into three layers that run separately and each do one job.

Tier	Job	In this project
Web (presentation)	Shows pages to the user and forwards requests	NGINX serving React and the InfraWatch dashboard
App (logic)	Processes requests and applies the rules	Node.js and Flask APIs
Database (data)	Stores information permanently	Aurora MySQL

This separation improves security, because users can reach only the web tier's load balancer. It also allows each tier to be scaled, updated or repaired on its own.

Before and after

In my original projects, each application was installed directly on its servers: install the language runtime, install libraries, edit configuration files and start the process with PM2 or systemd. Repeating this on every new server is slow, and one missed step breaks the server.

Area	Before	With this project
Installation	Manual commands on each server	Startup script runs automatically
Software on the server	Node.js, Python, NGINX and libraries	Docker and Git
Process management	PM2 or systemd	Docker restart policy
Infrastructure	Separate for each project	One shared setup
New server	Configured by hand	Created by Auto Scaling
What is Docker?

Docker packages an application together with everything it needs to run: the runtime, libraries and files. Three terms explain it:

Dockerfile: a text file with the steps to build the package.
Image: the finished package built from a Dockerfile.
Container: a running copy of an image.

A container shares the server's operating system kernel, so it is much lighter than a virtual machine and starts quickly.

Benefits of using Docker here

Isolation. Each application has its own runtime and libraries. Node.js 18 and Python 3.12 run on one server without affecting each other.

Consistency. Every server builds from the same Dockerfile, so the setup steps are identical. Library versions can still differ where they are not pinned.

Simple servers. The server needs only Docker and Git. Changing a runtime version means editing one line in a Dockerfile.

Better use of resources. Two applications share the same servers and load balancers instead of needing a separate set each.

Recovery. With --restart always, a stopped container is started again. If a whole server fails, Auto Scaling builds a replacement.

Smaller frontend image. The multi-stage React build leaves Node.js and build tools out of the final image.

The trade-off is that both applications share a server's CPU and memory, so heavy load on one can slow the other.

Where the Dockerfiles and scripts live
File	Location	Used for
Node API Dockerfile	node-app/application-code/app-tier/Dockerfile	node-app image
React Dockerfile	node-app/application-code/Dockerfile	node-web image
Flask API Dockerfile	infrawatch/Dockerfile	infrawatch image
Dashboard Dockerfile	infrawatch/web-tier/Dockerfile	infrawatch-web image
App server script	scripts/app-userdata.sh	User data of the app Launch Template
Web server script	scripts/web-userdata.sh	User data of the web Launch Template
How it works from start to finish

The code and Dockerfiles are kept on GitHub. The startup scripts are pasted into the User data field of two EC2 Launch Templates. A Launch Template is a saved server configuration: operating system, instance type, security group, IAM role and startup script.

When an Auto Scaling group needs a server, it launches one from the template. On first boot, the user data script runs once. It installs Docker and Git, downloads the code and builds the images on that server, then starts the containers. Once the health check passes, the load balancer sends it traffic.

Code changes reach the system the same way: push to GitHub, then start an instance refresh so new servers build the latest version.

1. Network

All resources run inside a custom VPC, docker-ex-vpc, which is a private network separate from other AWS resources. It is split into six subnets across two Availability Zones (ap-southeast-2a and 2b), so each tier exists in both zones.

Subnet type	Zone 2a	Zone 2b	Internet access
Public web	10.0.10.0/24	10.0.20.0/24	In and out through the Internet Gateway
Private app	10.0.30.0/24	10.0.40.0/24	Outbound only, through NAT
Private database	10.0.50.0/24	10.0.60.0/24	None required

Key points

Route tables control where each subnet's traffic can go.
Two NAT Gateways let private app servers download Docker, code and libraries without accepting connections from the internet.

VPC resource map

2. Security groups

A security group is a firewall attached to a resource. It decides who can connect and on which port. I created one group for each layer, and each rule names the security group of the previous layer as its source instead of an IP address. This keeps the rules valid when Auto Scaling replaces servers.

Security group	Attached to	Inbound ports	Allowed source
internet-facing-lb-sg	Public load balancer	80, 8080	Anywhere (0.0.0.0/0)
web-tier-sg	Web servers	80, 8080	internet-facing-lb-sg
internal-lb-sg	Internal load balancer	80, 5000	web-tier-sg
app-tier-sg	App servers	4000, 5000	internal-lb-sg
DB-sg	Aurora cluster	3306	app-tier-sg

Key points

Only the public load balancer is open to users.
The database accepts connections from app servers only.

Security groups

3. Database

Data is stored in an Amazon Aurora MySQL cluster with one writer and one reader instance. Keeping the database outside the application servers means servers can be deleted and recreated without losing data.

Key points

One cluster holds two databases, webappdb and infrawatch, so the applications stay separate.
Each app container creates its own tables at startup if they do not exist.
Database credentials reach the containers as environment variables and are not stored in this repository.

Aurora cluster

4. Servers

The web and app tiers run on separate EC2 instances spread across ap-southeast-2a and ap-southeast-2b. All of them use the same base setup, and Docker is the only platform software they need, so Node.js and Python are never installed on the server itself.

Setting	Web servers	App servers
Operating system	Amazon Linux 2023	Amazon Linux 2023
Instance type	t2.small (1 vCPU, 2 GiB)	t2.small (1 vCPU, 2 GiB)
Storage	8 GiB gp3 EBS root volume	8 GiB gp3 EBS root volume
Subnet	Public web	Private app
Public IP	Yes	No
Security group	web-tier-sg	app-tier-sg
Key pair	None	None

Why web servers have a public IP and app servers do not

A web server in a public subnet needs a public IP to reach the internet through the Internet Gateway. Its security group still allows web traffic only from the public load balancer. An app server has no public IP, so it cannot be reached from the internet at all. For downloads it goes out through a NAT Gateway.

Connecting to a server without SSH

I use AWS Systems Manager Session Manager, which works for private servers too. No port 22, key pair or bastion host is needed. The instance needs an IAM role that allows Systems Manager (for example AmazonSSMManagedInstanceCore) and outbound internet access.

Open EC2 → Instances and select the server.
Choose Connect → Session Manager → Connect.
Run:
bash
sudo -su ec2-user
sudo docker ps

EC2 instances

5. Auto Scaling

Each tier has an Auto Scaling group (web-tier-asg and app-tier-asg) that keeps at least 2 servers running and can grow to 4. Servers are created from a Launch Template, which includes a startup script.

When a new server starts, the script installs Docker and Git, clones the code, builds the images and starts the containers. No manual commands are needed. If a server fails its health check, the group replaces it.

Auto Scaling groups

6. Load balancers

A load balancer receives requests and shares them between healthy servers. This project uses two Application Load Balancers.

Load balancer	Type	Listeners	Purpose
web-public-alb	Internet-facing	80, 8080	Entry point for users
app-internal-alb	Internal	80, 5000	Passes API calls from web to app tier

The internal load balancer means the web tier needs only one address for the app tier, even though app servers and their IP addresses change.

Load balancers

7. Target groups and health checks

A target group lists the servers and the port a load balancer sends traffic to. The load balancer regularly calls /health on each server and sends traffic only to those that answer. Both applications share the same servers but have separate target groups, so each is checked on its own port.

infrawatch-tg (port 5000). The Flask API on the app servers, reached through the internal load balancer. Both targets are healthy.

infrawatch-tg

node-tg (port 4000). The Node.js API on the app servers, reached through the internal load balancer. Both targets are healthy.

node-tg

web-infra-tg (port 8080). The InfraWatch frontend on the web servers, reached through the public load balancer. Both targets are healthy.

web-infra-tg

web-node-tg (port 80). The React frontend on the web servers, reached through the public load balancer. Both targets are healthy.

web-node-tg

8. Docker containers

The docker ps output below shows an app server on the left and a web server on the right. Each runs two containers, one per application, and each container publishes its own port on the server.

Key points

The app server runs node-app (4000) and infrawatch (5000).
The web server runs node-web (80) and infrawatch-web (8080).
Containers use --restart always, so Docker starts them again if they stop or the server reboots.
The React image uses a multi-stage build: Node.js builds the site, and only the result is copied into a small NGINX image.

docker ps on app and web servers

Dockerfiles

A Dockerfile is the recipe for an image. There are four, one per service.

Node.js API. Installs the libraries, writes a DbConfig.js that reads environment variables, creates the table if missing and starts the API.

node-app/application-code/app-tier/Dockerfile

dockerfile
FROM node:18-bookworm-slim
RUN apt-get update && apt-get install -y default-mysql-client
WORKDIR /app
COPY package*.json ./
RUN npm install --omit=dev
COPY . .
RUN echo "module.exports = { DB_HOST: process.env.DB_HOST, DB_USER: process.env.DB_USER, DB_PWD: process.env.DB_PASSWORD, DB_DATABASE: 'webappdb' };" > DbConfig.js
EXPOSE 4000
CMD MYSQL_PWD="$DB_PASSWORD" mysql -h "$DB_HOST" -u "$DB_USER" -e "CREATE DATABASE IF NOT EXISTS webappdb; CREATE TABLE IF NOT EXISTS webappdb.transactions (id INT AUTO_INCREMENT PRIMARY KEY, amount DECIMAL(10,2), description VARCHAR(100));" && exec node index.js

React frontend. The first stage builds the site; the second keeps only the built files and NGINX.

node-app/application-code/Dockerfile

dockerfile
FROM node:18-bookworm-slim AS build
WORKDIR /app
COPY web-tier/ .
RUN npm install && npm run build

FROM nginx:alpine
RUN rm /etc/nginx/conf.d/default.conf
COPY nginx.conf /etc/nginx/nginx.conf
COPY --from=build /app/build /usr/share/nginx/html

Flask API. Installs the Python libraries, applies the database schema and starts Gunicorn.

infrawatch/Dockerfile

dockerfile
FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y default-mysql-client
WORKDIR /app
COPY app-tier/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app-tier/ .
COPY database/schema.sql .
EXPOSE 5000
CMD MYSQL_PWD="$DB_PASSWORD" mysql -h "$DB_HOST" -u "$DB_USER" < schema.sql && exec gunicorn --workers 1 --threads 8 --bind 0.0.0.0:5000 app:app

InfraWatch frontend. Plain HTML, CSS and JavaScript served by NGINX, so there is no build step.

infrawatch/web-tier/Dockerfile

dockerfile
FROM nginx:alpine
COPY index.html styles.css app.js /usr/share/nginx/html/
COPY infrawatch.conf /etc/nginx/conf.d/default.conf
9. Node.js application

This is the React application opened through the public load balancer. The database demo page adds and lists transactions (amount and description). Records shown here are stored in Aurora, which confirms that browser, web tier, app tier and database work together.

Node.js application

10. InfraWatch dashboard

InfraWatch is opened on port 8080 of the same public load balancer. Every 15 seconds each app container records CPU, memory, disk and load in the database, and the dashboard displays them.

Key points

The header shows which web server and app server answered the request.
Offline entries are servers that were replaced or terminated.
Because the collector runs inside a container, the IP shown is the container's address.

InfraWatch dashboard

Deploying it yourself
Create the VPC, subnets, Internet Gateway, NAT Gateways, route tables and security groups.
Create the Aurora MySQL cluster in the database subnets with DB-sg.
In scripts/app-userdata.sh, set your database endpoint, user and password in the Launch Template (never commit the password).
Create target groups, the internal load balancer and the app Auto Scaling group.
Put the internal load balancer DNS name in node-app/application-code/nginx.conf and infrawatch/web-tier/infrawatch.conf, then push.
Create the web Launch Template with scripts/web-userdata.sh, then the public load balancer and web Auto Scaling group.
App server startup script

scripts/app-userdata.sh

bash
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
Web server startup script

scripts/web-userdata.sh

bash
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
Verifying the deployment

On an app server:

bash
sudo docker ps
curl localhost:4000/health
curl localhost:5000/health/db

On a web server:

bash
curl localhost/api/transaction
curl localhost:8080/api/fleet

If something fails, check the startup log and container logs:

bash
sudo tail -30 /var/log/cloud-init-output.log
sudo docker logs --tail 20 <container-name>
Troubleshooting
Problem	Cause	Fix
Targets Unhealthy, database connection timed out	New servers did not have app-tier-sg	Added it in a new Launch Template version and replaced the servers
Docker build failed: Dockerfile not found	The web Dockerfiles were not yet in the repository	Added them in the correct folders
Credit

The Node app is based on the AWS three-tier architecture workshop.

Possible improvements
HTTPS on the public load balancer
Connect the apps to the Aurora cluster endpoint so they follow a database failover
Database password in AWS Secrets Manager instead of user data
Login for the InfraWatch dashboard
A CI/CD pipeline that builds images and pushes them to Amazon ECR
Cleaning up

Delete resources in this order to stop charges: Auto Scaling groups, load balancers, target groups, Aurora instances and cluster, NAT Gateways, Elastic IPs, then the VPC.
