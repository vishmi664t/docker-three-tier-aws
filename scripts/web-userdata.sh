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
