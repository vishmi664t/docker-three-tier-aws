# Two three-tier apps on one AWS infrastructure with Docker

A Node.js/React app and InfraWatch (Python Flask), running as containers on shared EC2 Auto Scaling groups.

## Architecture
User -> Public ALB -> Web tier (NGINX) -> Internal ALB -> App tier -> Aurora MySQL

| App | Web port | App port |
|---|---|---|
| Node app | 80 | 4000 |
| InfraWatch | 8080 | 5000 |

## Used
VPC, EC2, Launch Templates, Auto Scaling, Application Load Balancer, Aurora, Docker, NGINX

## Screenshots
![VPC](screenshots/01-vpc.png)
![Security groups](screenshots/02-security-groups.png)
![Aurora](screenshots/03-aurora.png)
![Instances](screenshots/04-instances.png)
![Auto Scaling](screenshots/05-asg.png)
![Load balancers](screenshots/06-load-balancers.png)
![Targets 1](screenshots/07-1healthy-targets.png)
![Targets 2](screenshots/07-2healthy-targets.png)
![Targets 3](screenshots/07-3healthy-targets.png)
![Targets 4](screenshots/07-4healthy-targets.png)
![Docker](screenshots/08-docker-ps.png)
![Node app](screenshots/09-node-app.png)
![InfraWatch](screenshots/10-infrawatch.png)

## Credit
The Node app is based on the AWS three-tier architecture workshop.
