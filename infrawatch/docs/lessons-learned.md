# Lessons learned

I deployed InfraWatch on Azure in three days. This is the honest list of what went wrong, how I found the cause, and what I would do differently. Most of the time went into **networking**, not code.

> ✏️ **Before publishing:** two entries below have a line marked *Root cause*. Replace the placeholder with the exact fix you found.

## 1. The original VM would not start after I captured its image
* **Symptom:** `Operation 'restart' is not allowed on VM ... since the VM is generalized`.
* **Cause:** capturing an image to Compute Gallery **generalizes** the source VM. It can never be started again.
* **Lesson:** capture the image last, delete the source VM, and build everything else from the scale set.

## 2. One extra zero in a load balancer rule
* **Symptom:** the web tier could not get an answer from the app tier, although every health probe looked fine.
* **Cause:** the rule's backend port was `40000` instead of `4000`. The probe has its own port, so the backends still showed healthy.
* **Lesson:** a probe only proves the probe port works. Always compare the **rule** port with the port the app listens on.

## 3. Bastion "Connection Error"
* **Symptom:** Bastion closed the session with a generic network error for scale set VMs.
* **Cause:** I picked *password* authentication for VMs that were created with an *SSH key*.
* **Lesson:** a generic error can hide a simple mistake. In the meantime, **Run command** (VM agent) let me work on the VM without SSH.

## 4. vCPU quota
* **Symptom:** scale set creation failed: `4 vCPUs are needed ... only 2 remain for the Standard Dnlv6 Family`.
* **Cause:** each VM family has its own quota (10 vCPUs on a fresh subscription).
* **Lesson:** right-size the VMs for the job (NGINX serving static files needs very little) or use another family.

## 5. Website timed out on the public IP although NGINX was healthy
* **Symptom:** `ERR_CONNECTION_TIMED_OUT`, even from a phone on mobile data.
* **How I debugged it:** `curl localhost/health` on the VM, load balancer rule and probe, backend pool, **Network Watcher → IP flow verify**, NSG association to the subnet, and the NGINX `access.log` to see whether probes reach the VM.
* **Root cause:** *(add your final fix here)*
* **Lesson:** a **Standard** Load Balancer and Standard Public IP are closed by default. The NSG must be **attached to the subnet** and must allow TCP 80 from the `Internet` tag and the probe from `AzureLoadBalancer`.

## 6. App VMs could not reach MySQL
* **Symptom:** `Can't connect to MySQL server ... (timed out)` and the API answered `database unavailable`.
* **How I debugged it:** `getent hosts` (DNS resolved to the private IP), `/dev/tcp` port test (blocked), restart of the server, Network Watcher IP flow verify in both directions, NSG rules and ranges.
* **Root cause:** *(add your final fix here)*
* **Lesson:** private access still obeys NSGs, and rules written for the README's CIDR ranges do not match a VNet that uses different ranges. Compare rules with the **real** subnet CIDRs.

## 7. AWS vs Azure mental model
In AWS you pick instances when you create the load balancer's target group. In Azure the load balancer starts with an **empty backend pool** and you attach the **scale set** to it when you create the scale set.

## My debugging toolbox

| Need | Tool |
|---|---|
| Work on a VM without SSH | VM → Run command → RunShellScript |
| Is the service up? | `systemctl status`, `journalctl -u infrawatch -n 50` |
| Is a port reachable? | `timeout 5 bash -c '</dev/tcp/HOST/PORT' && echo OPEN \|\| echo BLOCKED` |
| Is DNS private? | `getent hosts <server>.mysql.database.azure.com` |
| Which NSG rule blocks me? | Network Watcher → **IP flow verify** |
| Do probes reach NGINX? | `sudo tail /var/log/nginx/access.log` (look for `168.63.129.16`) |
| End to end chain | `curl localhost/api/fleet` on the web VM |
