# syntax=docker/dockerfile:1.7
ARG SIMC_REF=18428cd3902412abc8ee274d19567d603e674e66

FROM debian:bookworm-slim AS simc-toolchain
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates g++ git make \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src/simc
COPY infra/simc/gear-metadata.patch infra/simc/batch-initialization.patch infra/simc/auction-armor-reads.patch /tmp/
FROM simc-toolchain AS simc-build
COPY infra/simc/resource-enchants.patch infra/simc/drop-level-squish.patch infra/simc/modern-base.patch infra/simc/market-tuning.patch infra/simc/item-probes.patch infra/simc/item-stat-totals.patch infra/simc/item-effects.patch /tmp/
ARG SIMC_REF
RUN git init \
    && git remote add origin https://github.com/simulationcraft/simc.git \
    && git fetch --depth 1 origin "${SIMC_REF}" \
    && git checkout --detach FETCH_HEAD \
    && git apply --check /tmp/gear-metadata.patch /tmp/batch-initialization.patch /tmp/auction-armor-reads.patch \
    && git apply /tmp/gear-metadata.patch /tmp/batch-initialization.patch /tmp/auction-armor-reads.patch \
    && git apply /tmp/modern-base.patch /tmp/market-tuning.patch /tmp/item-probes.patch /tmp/item-stat-totals.patch \
    && git apply /tmp/item-effects.patch /tmp/drop-level-squish.patch /tmp/resource-enchants.patch \
    && make -C engine release -j4 SC_NO_NETWORKING=1

# Restrict spell indexing and the profile-guided layout to a separate
# executable. Both the DBC and the scheduler match the market engine.
FROM simc-build AS auction-build
RUN apt-get update && apt-get install -y --no-install-recommends bolt-19 && rm -rf /var/lib/apt/lists/*
COPY infra/simc/auction-family.patch infra/simc/role-spells.patch infra/simc/layout-auction.sh /tmp/
RUN git apply /tmp/role-spells.patch \
    && git apply --unidiff-zero /tmp/auction-family.patch \
    && make -C engine release -j4 SC_NO_NETWORKING=1 OPTS=-Wl,--emit-relocs \
    && sh /tmp/layout-auction.sh

# The market uses proofs tied to its exact DBC. Role simulations use the
# season's newer DBC in a separate executable and never share item caches.
FROM simc-toolchain AS role-build
RUN apt-get update && apt-get install -y --no-install-recommends bolt-19 && rm -rf /var/lib/apt/lists/*
COPY infra/simc/tank-rates.patch infra/simc/role-spells.patch infra/simc/layout-roles.sh /tmp/
ARG ROLE_SIMC_REF=8845492f54f3bf191ad79c09491c0c69d034ab28
# Upstream already initializes content_tuning_id and now sums repeated
# stat fields. Verify both patched translation units against the audited tree.
RUN git init \
    && git remote add origin https://github.com/simulationcraft/simc.git \
    && git fetch --depth 1 origin "${ROLE_SIMC_REF}" \
    && git checkout --detach FETCH_HEAD \
    && grep -Fq 'CLIENT_DATA_WOW_VERSION "12.1.7.71401"' engine/dbc/generated/client_data_version.inc \
    && git apply --exclude=engine/item/item.cpp -C1 /tmp/gear-metadata.patch \
    && git apply /tmp/batch-initialization.patch /tmp/auction-armor-reads.patch \
    && echo 'cb930a135d8b5ed71e82008a8e81fe5074f3493f4e06a7c28ef47da7c1d88748  engine/report/json/report_json.cpp' | sha256sum -c - \
    && echo 'feb7f88b03b8460e36e360053f2496a2c24c66335cf875eb9acd0b33324d1681  engine/dbc/sc_item_data.cpp' | sha256sum -c - \
    && git apply /tmp/tank-rates.patch /tmp/role-spells.patch \
    && make -C engine release -j3 SC_NO_NETWORKING=1 OPTS=-Wl,--emit-relocs \
    && sh /tmp/layout-roles.sh

FROM golang:1.26.6-bookworm AS worker-build
WORKDIR /src
COPY backend/go.mod backend/go.sum ./
RUN go mod download
COPY backend/ ./
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/rotation-sim-worker ./cmd/rotation-sim-worker

FROM debian:bookworm-slim
ARG SIMC_REF
LABEL org.opencontainers.image.source="https://github.com/simulationcraft/simc" \
      net.gildra.simc.revision="${SIMC_REF}"
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgcc-s1 libstdc++6 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 65532 --home-dir /nonexistent --shell /usr/sbin/nologin gildra
COPY --from=simc-build /src/simc/engine/simc /opt/simc/simc
COPY --from=simc-build /src/simc/COPYING /opt/simc/COPYING
COPY --from=simc-build /src/simc/profiles/MID2 /opt/gildra/profiles/MID2
COPY --from=auction-build /src/simc/engine/simc /opt/simc/auction/simc
COPY --from=role-build /src/simc/engine/simc /opt/simc/roles/simc
COPY --from=role-build /src/simc/COPYING /opt/simc/roles/COPYING
COPY --from=worker-build /out/rotation-sim-worker /usr/local/bin/rotation-sim-worker
ENV SIMC_BINARY=/opt/simc/simc \
    SIMC_ROLE_BINARY=/opt/simc/roles/simc \
    SIMC_FURY_PROFILE=/opt/gildra/profiles/MID2/MID2_Warrior_Fury.simc \
    SIMC_PROFILE_DIR=/opt/gildra/profiles/MID2 \
    SIMC_ITERATIONS=750 \
    ROTATION_WORKER_ADDR=0.0.0.0:8080
USER 65532:65532
EXPOSE 8080
ENTRYPOINT ["/usr/local/bin/rotation-sim-worker"]
