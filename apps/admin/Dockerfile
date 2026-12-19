# STCL web panel: a static Vite build served by nginx. Build from the
# repository root; the API URL is compiled into the bundle, so it is a build
# argument, not a runtime variable:
#
#     docker build -f apps/admin/Dockerfile \
#       --build-arg VITE_API_BASE_URL=https://api.example.com/api/v1 -t stcl-admin .

# ---------------------------------------------------------------- build
FROM node:24-alpine AS build

WORKDIR /app
COPY apps/admin/package.json apps/admin/package-lock.json ./
RUN npm ci

COPY apps/admin/ ./
ARG VITE_API_BASE_URL=http://localhost:8000/api/v1
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

# ---------------------------------------------------------------- serve
FROM nginx:1.29-alpine

COPY apps/admin/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD wget -q --spider http://127.0.0.1/ || exit 1
