FROM nginx:1.27-alpine
COPY frontend/index.html /usr/share/nginx/html/index.html
COPY frontend/landing.html /usr/share/nginx/html/landing.html
COPY frontend/landing-ai.html /usr/share/nginx/html/landing-ai.html
COPY frontend/privacidad.html /usr/share/nginx/html/privacidad.html
COPY frontend/assets /usr/share/nginx/html/assets
COPY nginx/default.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
