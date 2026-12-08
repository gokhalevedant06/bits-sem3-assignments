# Dataset and seed corpus sources

The 8 starter text notes and 48 instruction/response examples were curated and paraphrased from these public references. They are not verbatim reproductions of the source pages. The dataset metadata CSV maps each record to a topic and a seed note.

| Seed note | Topic | Official reference |
|---|---|---|
| `01_ssh_remote_access.txt` | OpenSSH installation, configuration, syntax check, service restart | https://ubuntu.com/server/docs/how-to/security/openssh-server/ |
| `02_firewall_ufw.txt` | UFW status, allow/deny rules, numbered rules, dry-run, source restrictions | https://ubuntu.com/server/docs/how-to/security/firewalls/ |
| `03_dns_diagnostics.txt` | DNS basics, dnsutils, BIND9 configuration and service restart | https://ubuntu.com/server/docs/how-to/networking/install-dns/ |
| `04_apt_package_management.txt` | APT update, install, remove, purge, upgrade, apt-get in scripts | https://ubuntu.com/server/docs/how-to/software/package-management/ |
| `05_user_accounts_and_privileges.txt` | Ubuntu root account defaults, sudo, local users and groups | https://ubuntu.com/server/docs/how-to/security/user-management/ |
| `06_storage_and_disk_capacity.txt` | LVM physical volumes, volume groups, logical volumes, resizing | https://ubuntu.com/server/docs/how-to/storage/manage-logical-volumes/ |
| `07_networking_netplan.txt` | Netplan configuration and network troubleshooting | https://ubuntu.com/server/docs/explanation/networking/configuring-networks/ |
| `08_service_status_and_logs.txt` | systemd service status and journal triage (general Ubuntu Server operations) | https://ubuntu.com/server/docs/ |

## Suggested official sources for the complete Variant 5 corpus

The assignment's Enterprise Variants guide lists these as suitable sources:
- Ubuntu Server documentation: https://ubuntu.com/server/docs/
- Red Hat Enterprise Linux documentation: https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/9
- Microsoft Learn: https://learn.microsoft.com/
- ServiceNow public documentation: https://docs.servicenow.com/
- ITIL publications / overview: https://www.axelos.com/

For each PDF collected, note the title, product/version, organisation, URL, download date, and page count. Prefer public, current vendor documentation. Do not scrape internal or confidential runbooks without authorisation.

## Limitations
- The seed notes are a small smoke-test corpus, not a complete CPT dataset.
- The instruction pairs are manually written examples. Check them against the exact documentation version you use.
- Commands that change access, firewall rules, storage, user privileges, or production services require local approval and a change window. The assistant should explain checks and safeguards rather than encourage blind execution.
