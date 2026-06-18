# Intersight Server Automation with Ansible

Ansible automation for managing Cisco UCS servers through Cisco Intersight (Intersight Managed Mode). The goal is to cover the full lifecycle of a server — from provisioning the underlying domain/chassis/server profiles, to OS installation, to day-2 configuration — using the `cisco.intersight` collection and the Intersight REST API.

## Status

The repository is being built up incrementally. Today the focus is **OS installation**: triggering an OS deploy on an already-provisioned server, waiting for the install to finish, and configuring the freshly installed host. Future work will expand into:

- UCS Domain Profile deployment (fabric interconnect policies, port policies, VLANs, QoS, etc.)
- Chassis Profile deployment
- Server Profile and Server Profile Template deployment (boot order, BIOS, storage, LAN/SAN connectivity, pools)
- Day-2 operations against deployed servers

The `playbooks/`, `vars/`, and `templates/` directories already contain stubs and in-progress work for some of these — see `CLAUDE.md` for project-wide conventions.

## Repository Layout

```
intersight_ucs_automation/
├── playbooks/          # One playbook per workflow
├── vars/               # User-facing variables, one file per playbook
├── templates/          # Jinja templates for large/repetitive REST api_body payloads
├── kickstart_images/   # Kickstart files referenced by OS install workflows
├── api_sandbox/        # Standalone Python helper + sample requests for raw API calls
└── intersight_key.pem  # Intersight API private key (gitignored)
```

## Ansible Concepts Used Here

A short tour of the moving pieces, in the order Ansible itself layers them:

- **Inventory** — the list of hosts Ansible can talk to, usually a static file (`/etc/ansible/hosts` or a project-local `inventory.ini`). It groups hosts and attaches connection variables (user, SSH key, etc.) to them.
- **Groups & Hosts** — an inventory entry is either a single **host** (e.g. `server-test-01`) or a **group** (e.g. `[newly_installed]`) that bundles hosts so plays can target them by name. A play targets a group; tasks run once per host in that group.
- **Playbook** — a YAML file containing one or more **plays**. Each playbook in this repo lives under `playbooks/`.
- **Play** — a block in the playbook that binds a list of tasks to a target (`hosts:`) and a connection style. Many tasks here run against `localhost` because they only call the Intersight API; tasks that touch the deployed OS run against the relevant host group.
- **Task** — a single step inside a play. Each task invokes one **module** with parameters and is the unit Ansible reports as `ok` / `changed` / `failed`.
- **Module** — the actual code that runs (often on the remote host). Common ones in this repo: `cisco.intersight.intersight_rest_api` (HTTP to Intersight), the dedicated `cisco.intersight.intersight_*_policy` modules, `ansible.builtin.set_fact`, `ansible.builtin.assert`, `ansible.builtin.add_host`, `ansible.builtin.dnf`, `ansible.posix.firewalld`.

### In-memory inventory trick: `add_host` between plays

A subtle but important pattern used in this repo: when a playbook **provisions a host and then configures it**, the host doesn't exist yet at playbook start, so there's nothing to put in a static inventory file.

The fix is `ansible.builtin.add_host`, which **mutates the in-memory inventory mid-playbook**. After the install/provisioning step completes, a task like this registers the new host:

```yaml
- name: Add freshly installed server to in-memory inventory
  ansible.builtin.add_host:
    name: "{{ hostname }}"
    ansible_host: "{{ ip_address }}"
    ansible_user: "{{ post_install_user }}"
    ansible_password: "{{ post_install_password }}"
    ansible_become_password: "{{ post_install_password }}"
    ansible_ssh_common_args: '-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null'
    groups: newly_installed
```

A **subsequent play** in the same playbook then targets that group:

```yaml
- name: Configure newly deployed RHEL server
  hosts: newly_installed
  ...
```

Because plays evaluate in order, the second play sees the host the first play just added. The change is purely in-memory and disappears at the end of the run — no inventory file to maintain, nothing to clean up. This is the standard Ansible pattern for "provision then configure" workflows.

## Prerequisites

```bash
ansible-galaxy collection install cisco.intersight ansible.posix
brew install sshpass    # or: dnf install sshpass
```

Required environment variables (consumed by the vars files):

```bash
export INTERSIGHT_API_KEY_ID="<api-key-id>"
export INTERSIGHT_API_PRIVATE_KEY="$(cat intersight_key.pem)"
```

---

## Workflow: OS Installation (`playbooks/deploy_os.yaml`)

End-to-end RHEL 10 installation on a UCS server through the Intersight OS Install API, followed by Red Hat registration and Apache deployment on the new host.

### What it does

The playbook runs in six phases. Phases 1–5 run against `localhost` (Intersight API calls only); phase 6 runs against the freshly installed host.

| Phase | Description |
|---|---|
| 1. Resolve Moids | Looks up the Organization, Server (`/compute/Blades`), OS Image, SCU, and Configuration File by name. |
| 2. Validate Moids | Asserts every name resolved to a non-empty Moid before continuing. |
| 3. Trigger OS install | Posts to `/os/Installs` with an `api_body` rendered from `templates/os_install_api_body.yml.j2`. |
| 4. Poll OS install | Polls `/os/Installs` until `OperState == CompletedOk` and `WorkflowInfo.Status` is terminal (max 20 retries × 120 s). |
| 5. Wait for Power Cycle | Watches `/workflow/WorkflowInfos` for the post-install **Power Cycle** workflow on the server's Blade Moid created at/after the install's `CreateTime` — Intersight runs this as a separate workflow once the install finishes so the server boots into the new OS. |
| 6. Register and configure host | `add_host`s the new server, waits for SSH, then in a second play registers it with Red Hat via `rhc connect`, installs `httpd`, enables the service, and opens HTTP in firewalld. |

The play is split into two tagged stages so install and post-install steps can be run independently:

| Tag | Stage | Target |
|---|---|---|
| `os_install` | Phases 1–6 up to the SSH wait | `localhost` |
| `os_config` | Red Hat registration, Apache install, firewalld | newly installed server |

### Configuration

All user-facing settings live in `vars/os_install_vars.yml`:

- **Resource names** resolved to Moids at runtime: `org_name`, `server_name`, `os_image_name`, `scu_name`, `config_file_name`. Must already exist in Intersight.
- **Network config** for the new host: `hostname`, `ip_address`, `netmask`, `gateway`, `nameserver`, `network_device`, `ip_config_type`, `ip_version`.
- **Install target** (virtual drive): `install_target_name`, `install_target_storage_controller_slot_id`, `install_target_id`.
- **Credentials**: `root_password` for the install, `post_install_user` / `post_install_password` for SSH, `rhc_activation_key` / `rhc_organization` for Red Hat registration.

The Kickstart file used by the install is `kickstart_images/RHEL10.ks` and must be uploaded to Intersight as the `config_file_name` referenced above.

### Running

End-to-end (install + post-install configuration):

```bash
ansible-playbook playbooks/deploy_os.yaml
```

Install only:

```bash
ansible-playbook playbooks/deploy_os.yaml --tags os_install
```

Post-install only (against an already-installed host):

```bash
ansible-playbook playbooks/deploy_os.yaml --tags os_config
```

---

## Exploring the Intersight API

Before extending a playbook (e.g., adding a new lookup, changing an OData filter, or debugging a Moid resolution), it helps to hit the API directly. `api_sandbox/intersight_request.py` is a small helper for exactly that — describe a request in YAML and the script signs and sends it, then prints the JSON response.

```bash
python api_sandbox/intersight_request.py api_sandbox/requests/get_physical_servers.yaml
```

Example request file:

```yaml
method: GET
url: /compute/Blades
params:
  $top: 5
  $select: Name,Serial,Moid
  $filter: "Name eq 'CX-DCC-DL2-S9108-AI-1-1-5'"
```

Sample requests under `api_sandbox/requests/` cover the endpoints used by the current playbooks (`/compute/Blades`, `/os/Installs`, `/workflow/WorkflowInfos`, `/network/Elements`, etc.) and are a good starting point for experimenting with OData `$filter`, `$select`, and `$expand` clauses before wiring them into Ansible tasks. Set `KEY_ID` and `KEY_FILE` at the top of `intersight_request.py` first.

Full API reference: https://intersight.com/apidocs/introduction/overview/
