# Caddy for Njord's home-network mode (compose.home.yaml), run as an unprivileged user.
# Built with the Cloudflare DNS module, so it can get a real Let's Encrypt certificate for a name
# you own without opening anything to the internet (NJORD_TLS=cloudflare, see the README).
# caddy-dns/cloudflare is Apache-2.0, its libdns libraries MIT.
FROM caddy:2.11-builder AS build
RUN xcaddy build --with github.com/caddy-dns/cloudflare@v0.2.4

FROM caddy:2.11
COPY --from=build /usr/bin/caddy /usr/bin/caddy
# The builder marks the binary to bind low ports by itself; compose already allows them with a
# sysctl, and with every capability dropped a marked binary is refused at start ("operation not
# permitted").
RUN setcap -r /usr/bin/caddy
# The official image runs as root; this one owns its data folders so it does not need to.
RUN addgroup -S -g 10002 caddy && adduser -S -D -H -u 10002 -G caddy caddy \
    && chown -R caddy:caddy /data /config
COPY Caddyfile /etc/caddy/Caddyfile
USER caddy
