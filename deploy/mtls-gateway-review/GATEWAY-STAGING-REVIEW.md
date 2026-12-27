# K-01 — isolated Docker gateway, deployment review only

No launch, installation, image pull, certificate issuance, external port probe,
SSH access, firewall/DNS or VPS change authorized by this document. It is not
a Compose file or an executable installer. It deliberately contains no actual
domain, owner, server address, account identifier or production container name.

## Read-only evidence and missing checks

Owner's recent diagnostic: 2 CPU / ~3.8 GiB RAM; no TCP listener shown by ss
on 80/443/8443; two existing Docker service mappings were reported on IPv4 TCP
8080 and 8000, actual HostIp masked. Existing Nginx/Certbot host executable
availability negative, OpenSSL available. Exact image for a dedicated
maintained proxy not established. These facts do not show that the current
API is publicly reachable or safely private, or that port 443 is absolutely
free. Host ss only describes listening sockets, not all Docker DNAT/routing
mappings; stopped containers and future restarts may have configured mappings
not active now. Docker Swarm/host networking/routed bridges add more ambiguity.

Before any activation, obtain a separately approved read-only local inventory
that classifies both configured and effective Docker mappings, including
IPv6, without disclosing IPs or other container details. Appendix A is an
unexecuted proposed diagnostic for an existing Linux Docker CLI and Python3,
not a new install. If missing/unavailable/permission denied, stop and report
unknown. Do not use sudo, alter Docker context, or connect to a remote daemon.
No screenshot of raw docker inspect, complete daemon config, env, firewall
rules, keys, or IP addresses. Only output classification/counts.

Classification table:
- HostIp "" (unset/default) = DEFAULT_UNKNOWN: may publish all IPv4 and IPv6;
  bridge/daemon defaults matter. Never label safe.
- 0.0.0.0 = IPV4_ALL; :: = IPV6_ALL. Neither is proof of external reachability
  or of only one address family. NAT/proxy and routing may affect both.
- 127.0.0.0/8 = IPV4_LOOPBACK; ::1 = IPV6_LOOPBACK. Local intended bind, not
  independently proven unreachable from other networks. Check Docker version
  (older releases had a loopback LAN exposure caveat), routing/firewall.
- other IPv4/IPv6 = SPECIFIC_NONLOOPBACK. Could be private/public/global/LAN;
  report only family and class; do not infer reachable/unreachable.
- IPv4-mapped IPv6, scoped, malformed or unsupported addresses = UNKNOWN.
- HostPort blank/0 in configured bindings = AUTO_OR_UNSET; runtime may
  allocate a host port. Blank effective HostPort can also mean routed mode.
  Treat as ambiguous, not free.
- Port entry with null/no bindings in effective map = UNPUBLISHED_REPORTED,
  not proof of no direct routing or host-network access.
- HostConfig.PublishAllPorts true is an additional dynamic publication risk.
- Host network/share-other-container/Swarm/routed or unreviewed driver may
  bypass the simple host binding model.

Docker packet filtering can divert published port traffic through NAT and
forward chains before ordinary UFW INPUT/OUTPUT rules. Do not trust a UFW
status screenshot as proof of exposure denial. Review IPv4/IPv6, host
firewall backend (iptables/nftables), Docker routing/gateway modes and
provider network firewall separately, without changing anything. Do not
disable Docker firewall management, reset chains, or alter existing
fingerprints to force readiness. No probing public ports during this
source-only phase.

If existing 8000/8080 are potentially nonloopback and their actual
reachability is unresolved, mark a security blocker. The new gateway MUST
NOT proxy the existing API or existing frontend on those ports, and must not
reuse their data/shared network. Before declaring whole-system private,
separately obtain owner authorization for any remediation of a confirmed
old exposure, or leave production unchanged and explicitly acknowledge that
limitation. Do not activate a new domain/gateway under the assumption that
existing services are already secure.

## Candidate topology (design, not Compose)

First repeat the already-familiar offline release staging pattern:
- exact approved candidate artifact/manifest/image digest, offline verifier,
  no pulling/building or substitute image; stable recovery image preserved.
- distinct project identifier, directory, isolated volumes and synthetic data;
  no existing project/volumes/container/network attach, no Docker socket
  mounted, no host network, no privileged mode or increased rights.
- nonroot services, read-only root filesystem except dedicated directories,
  drop capabilities, no-new-privileges, bounded logs, memory/PID/CPU caps,
  explicit deadline/no automatic restart for initial acceptance.
- reference initial candidate budget <=512 MiB / <=0.75 CPU / 64 PIDs and
  separately estimated gateway <=128 MiB / <=0.25 CPU / 32 PIDs only as
  conservative test targets; actual gateway image/module/resource footprint
  unverified. Confirm cgroup resource enforcement, disk and current memory
  availability and no swap pressure before starting; do not take down
  production to create headroom. No local model/provider/voice/agent enabled.

Prefer private backend with NO network (network_mode:none) and a single
dedicated private Unix-domain socket shared only with the exact gateway,
if both reviewed container images and shared-volume ownership/permissions
prove safe. Backend has no published ports or external routes; gateway
does not receive access to backend DB/data volume, only a dedicated socket
volume with narrowly controlled permissions. The old source prototype used
a bounded relay, but this design does not assume UDS works on the VPS.
Alternatively, a separate per-project internal-only Docker network with only
the two verified services (internal:true, no external network attachments);
backend has no published ports, no host/network-sharing mode, no ability
to reach provider. A gateway-only ingress network would be separate,
not shared with production. Host/root/Docker administrators may still reach
internal resources; this is not protection against the host administrator.
Review direct routing, internal network IPs/modes, egress and firewall
before activation. No general proxy, bind generic backend ports, expose DB
or grant access to existing containers.

Gateway is maintained and separately verified (such as Nginx container
with SSL module), not custom authentication. Existing live frontend image
must not be repurposed or assumed suitable. No verified runnable gateway
image yet; no download or installation requested. Existing source-only
mTLS review artifact remains design-only. Exact dedicated hostname and
strict default-deny/unrecognized host, full TLS chain, client certificate
required, pinned dedicated client CA + signed current CRL, exact leaf
serial allowlist, no unauthenticated upstream, no wildcard permissive
fallback, no generic proxy. Strip legacy token and authenticated identity
headers; backend still requires K-01 browser password and durable
Secure/HttpOnly/SameSite Strict cookie; APP_API_TOKEN disabled.
Only dedicated gateway may eventually bind a reviewed host endpoint, not
the backend. Prefer standard 443 only if complete inventory and explicit
approval permit. First verify local synthetic route only, no public bind.
A loopback-only publisher is not permanent iPhone access; owner must accept
reachable mTLS gateway or another authorized private route. No external
HTTP app endpoint or mTLS bypass. Do not open 80 merely to redirect.
Do not start any public DNS or TLS route for this design.

## Sequenced gates (each transition requires explicit owner review)

0. Confirm exact candidate, private root, backup and recovery hashes;
   prove production baseline unchanged; complete read-only bind/firewall
   and resource/engine checks. Resolve uncertainties and obtain verified
   already-available gateway image/module, or stop at design. No new service
   or dependency installed by this document.
1. Dedicated registered domain/subdomain: only after owner approves
   DNS/CT publication. Establish TXT DNS-01 challenge first (manual or
   narrowly scoped delegated validation), without app A/AAAA or public HTTP
   bind; verify legitimate public certificate+key pair+chain and exact SAN.
   No broad registrar API key, no public upload of secrets, no assumption
   automatic DNS-01 API. Server cert renewal plan, separately offline
   client CA/CRL and spare recovery identity must be ready.
2. Isolated local synthetic stage: use exact fresh volumes, verify backend
   has no publish/no route and only reviewed gateway can access it;
   no public route or actual user data. Prove trusted local TLS, no/malformed/
   foreign/revoked/unlisted client cert denies upstream; wrong SNI/Host,
   duplicate host, forwarded auth spoof and unauthenticated direct routes
   refused. Valid cert alone still yields 401 on app private endpoints.
   Actual owner app login/GET session/logout and offline replay protection,
   no private cached records. Check expiry/CRL, deny old connections after
   stop/restart. Resource/backup/restore gates and unchanged production.
3. Only after owner separately authorizes public protected gateway:
   validate no current container collision, exact reviewed IPv4 and IPv6
   bind/routing/firewall, no direct backend paths or HTTP app leaks.
   Activate exact gateway only, mTLS already mandatory. Independently
   authorized acceptance tests from appropriate device/network, never
   unauthenticated public app or scanning other services. If existing
   exposure unresolved, stop and report. Do not publish application DNS A
   before protected route acceptance. Keep AAAA absent until IPv6 security
   independently validated; never rely on omission of AAAA alone to prevent
   IPv6 access. Bind policy must explicitly reject unintended family.
4. Only with separate permission after gate 3: publish dedicated app A
   (and AAAA only if approved and tested), confirm DNS answers exactly correct
   address. Public DNS/IP/CT metadata visible; no personal identifiers.
   Safari and PWA physical iPhone: browser normal trust/hostname, actual
   device identity selection, app auth/logout+401, 2/2 icon launches,
   Wi-Fi/mobile and usual VPN configuration, connection loss/reconnect
   without automatic login. No insecure warning bypass or second VPN change.
5. Owner-reviewed permanent mode only after staged acceptance; candidate
   with synthetic data is not production data. Separate approval for real
   backup/import, external CORE/provider costs, actual service supervision
   and renewal/watchdog. Never assume permissions across these transitions.

## Stop and rollback

Prepare exact new project identity/labels, expected IDs/image digests,
private directory/volume ownership, prior production container ID/image/
StartedAt/restart counts/health, port mappings and old stage identities.
No raw secrets/config in report. Store private backup/recovery fingerprints
and independent TLS generation floor. If any gate fails: stop only the
exact newly created dedicated gateway first, terminate all old gateway
workers/active connections; verify its listener/published mapping gone,
then stop only the exact new synthetic backend. Keep synthetic volumes
and logs until owner approves cleanup; no docker system prune, no down
-v, no stop production, no replacement of previous images, no broad network
or firewall changes. No blind retry. Compare old fingerprints and health;
if fail, report immediately without automated repair of production.
If new DNS A was separately published, reverting that exact newly approved
record requires reviewed identity and permission; DNS TTL/cache means
DNS removal is not immediate access revocation, so stop gateway first.
Reopening old *security* state (revoked cert, CRL, old session signing key)
is never safe rollback. Existing recovery console is needed if owner
loses phone; no new public admin endpoint. No user-data deletion.

## Appendix A — proposed read-only local classification

The following Python-only diagnostic is included for private review, not
executed here. It chooses the fixed local system Docker Unix socket and
does not fall back, read container environments or print IPs, names, IDs,
network names, keys or raw errors. Existing docker permissions only.
Do not paste if Python3/Docker unavailable or new access required.
It cannot prove remote reachability or detect non-Docker listeners.
Run only if separately approved/readiness requires it, and relay labels
only. A state change/error during inspection means result is incomplete.

    python3 -I - <<'PY'
    import ipaddress, json, os, re, subprocess
    D=["docker","--host","unix:///var/run/docker.sock"]
    ENV={"PATH":"/usr/bin:/usr/local/bin:/bin","HOME":os.path.expanduser("~"),"LANG":"C"}
    TARGET={80,443,8443,8000,8080}
    def call(*args):
        p=subprocess.run(D+list(args),env=ENV,stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10)
        if p.returncode or len(p.stdout)>262144: raise ValueError()
        return p.stdout.decode("ascii")
    def family(value):
        if type(value) is not str:return "UNKNOWN"
        if value=="":return "DEFAULT_UNKNOWN"
        if "%" in value:return "UNKNOWN"
        try:a=ipaddress.ip_address(value)
        except ValueError:return "UNKNOWN"
        if a.version==6 and a.ipv4_mapped is not None:return "UNKNOWN_MAPPED_IPV6"
        tag="IPV"+str(a.version)
        if a.is_unspecified:return tag+"_ALL"
        if a.is_loopback:return tag+"_LOOPBACK"
        return tag+"_SPECIFIC_NONLOOPBACK"
    def mappings(data,label):
        if data is None:data={}
        if type(data) is not dict:raise ValueError()
        if not data:print(label,"NO_MAPPING_ROWS")
        for key,bindings in sorted(data.items()):
            if not re.fullmatch(r"[0-9]{1,5}/(?:tcp|udp|sctp)",key):raise ValueError()
            container,proto=key.split("/")
            if not 1<=int(container)<=65535:raise ValueError()
            if bindings is None or bindings==[]:
                print(label,"UNPUBLISHED_REPORTED","container="+container+"/"+proto)
                continue
            if type(bindings) is not list:raise ValueError()
            for item in bindings:
                if type(item) is not dict:raise ValueError()
                hp=item.get("HostPort")
                if hp in ("","0"):host="AUTO_OR_ROUTED"
                elif type(hp) is str and hp.isascii() and hp.isdigit() and 1<=int(hp)<=65535:
                    host=str(int(hp))
                else:host="UNKNOWN_PORT"
                # Numeric host ports are relevant, not actual interface IPs.
                focus="TARGET" if host in {str(n) for n in TARGET} else "OTHER_OR_UNKNOWN"
                print(label,focus,"host_port="+host,"container="+container+"/"+proto,
                      "bind="+family(item.get("HostIp")))
    try:
        # Swarm/routing ambiguity remains if daemon state cannot be verified.
        swarm=call("info","--format","{{.Swarm.LocalNodeState}}").strip()
        print("SWARM_INACTIVE" if swarm=="inactive" else "SWARM_OTHER_OR_UNKNOWN")
        ids=call("ps","-aq","--no-trunc").splitlines()
        if len(ids)>100 or any(not re.fullmatch(r"[0-9a-f]{64}",v) for v in ids):raise ValueError()
        template="{{json .State.Running}}\n{{json .HostConfig.NetworkMode}}\n{{json .HostConfig.PublishAllPorts}}\n{{json .HostConfig.PortBindings}}\n{{json .NetworkSettings.Ports}}"
        for i,cid in enumerate(ids,1):
            values=call("container","inspect","--format",template,cid).splitlines()
            if len(values)!=5:raise ValueError()
            running,mode,publish,configured,effective=map(json.loads,values)
            if type(running) is not bool or type(mode) is not str or type(publish) is not bool:raise ValueError()
            kind=("HOST_NETWORK" if mode=="host" else "SHARED_CONTAINER_NETWORK" if mode.startswith("container:")
                 else "NO_NETWORK" if mode=="none" else "BRIDGE_OR_UNREVIEWED_NETWORK")
            print("CONTAINER_INDEX",i,"RUNNING" if running else "STOPPED",kind,
                  "PUBLISH_ALL" if publish else "PUBLISH_ALL_FALSE")
            mappings(configured,"CONFIGURED")
            mappings(effective,"EFFECTIVE")
        if call("ps","-aq","--no-trunc").splitlines()!=ids:raise ValueError()
        print("READ_ONLY_MAPPING_INVENTORY_COMPLETE_NOT_REACHABILITY_PROOF")
    except (OSError,ValueError,TypeError,subprocess.SubprocessError):
        print("MAPPING_INVENTORY_INCOMPLETE_NO_ACTIVATION")
        raise SystemExit(2)
    PY

The block is illustrative and not runtime-rehearsed against the actual host.
Raw template output is held privately in memory and filtered. No network
name/driver/firewall inference is made; separately authorized review remains
necessary. Empty/effective null mapping rows are labeled as reported, not proof of isolation; indexes denote
each container even if no mappings. Never interpret absence of a printed
target port as permission to publish it. For copy/paste remove the common
four-space Markdown indentation, if approved.

## References

- https://docs.docker.com/engine/network/port-publishing/
- https://docs.docker.com/engine/network/packet-filtering-firewalls/
- https://docs.docker.com/engine/network/firewall-iptables/
- https://docs.docker.com/engine/network/firewall-nftables/
- https://docs.docker.com/compose/how-tos/networking/
- https://docs.docker.com/reference/compose-file/networks/
- https://docs.docker.com/reference/cli/docker/container/inspect/
- https://letsencrypt.org/docs/challenge-types/
