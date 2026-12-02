# Caddy for Njord's home-network mode (compose.home.yaml), run as an unprivileged user.
# The official image runs as root; this one owns its data folders so it does not need to.
FROM caddy:2.11
RUN addgroup -S -g 10002 caddy && adduser -S -D -H -u 10002 -G caddy caddy \
    && chown -R caddy:caddy /data /config
COPY Caddyfile /etc/caddy/Caddyfile
USER caddy
