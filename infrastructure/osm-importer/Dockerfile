FROM debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends osm2pgsql postgresql-client ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY import.sh /scripts/import.sh
RUN chmod +x /scripts/import.sh

ENTRYPOINT ["/scripts/import.sh"]
