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
