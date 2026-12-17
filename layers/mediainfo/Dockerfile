# Build AWS Lambda Layer for MediaInfo CLI (x86_64 / Amazon Linux 2023)
# Compatible with Python 3.12 / Node.js 22.x Lambda runtimes (/opt/bin/mediainfo)
#
# Export mediainfo-layer.zip to current folder:
#   docker build --target export --output type=local,dest=. .

FROM --platform=linux/amd64 amazonlinux:2023 AS builder

ARG MEDIAINFO_VERSION=26.10

# --allowerasing allows libcurl-devel/curl to replace minimal curl packages in AL2023
RUN dnf install -y --allowerasing \
        autoconf \
        automake \
        curl \
        gcc \
        gcc-c++ \
        libcurl-devel \
        libtool \
        make \
        pkgconfig \
        tar \
        xz \
        zip \
        zlib-devel && \
    dnf clean all

WORKDIR /build

RUN curl -fsSL "https://mediaarea.net/download/binary/mediainfo/${MEDIAINFO_VERSION}/MediaInfo_CLI_${MEDIAINFO_VERSION}_GNU_FromSource.tar.xz" -o mediainfo.tar.xz && \
    tar -xf mediainfo.tar.xz && \
    cd MediaInfo_CLI_GNU_FromSource && \
    ./CLI_Compile.sh --with-libcurl

RUN mkdir -p /output/bin && \
    cp /build/MediaInfo_CLI_GNU_FromSource/MediaInfo/Project/GNU/CLI/mediainfo /output/bin/mediainfo && \
    strip /output/bin/mediainfo && \
    chmod 0755 /output/bin/mediainfo && \
    ldd /output/bin/mediainfo

WORKDIR /output
RUN zip -r /mediainfo-layer.zip bin/

FROM scratch AS export
COPY --from=builder /mediainfo-layer.zip /mediainfo-layer.zip
