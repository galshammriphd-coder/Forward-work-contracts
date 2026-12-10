# ── مرحلة البناء ──
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG VITE_DEFAULT_MODEL=openai/gpt-4o-mini
ENV VITE_DEFAULT_MODEL=$VITE_DEFAULT_MODEL
RUN npm test && npm run build

# ── مرحلة التشغيل: ملفات ثابتة فقط، بلا خادم تطبيقات ولا قاعدة بيانات ──
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
