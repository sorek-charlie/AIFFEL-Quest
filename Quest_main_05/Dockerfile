# 소렉스튜디오 — 서버 배포용 이미지 (나: STUDIO_MODE=api, 다: STUDIO_MODE=demo)
# 빌드: docker build -t sorex-studio .     실행: docker run -p 4545:4545 -e STUDIO_MODE=demo sorex-studio
FROM node:22-bookworm-slim

# 사진 → 그림 엔진(tools/artify.py)에 필요한 Python · numpy · Pillow · OpenCV
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-pip python-is-python3 \
 && pip install --no-cache-dir --break-system-packages numpy pillow opencv-python-headless \
 && rm -rf /var/lib/apt/lists/*

# Claude Code CLI — api 모드에서 ANTHROPIC_API_KEY 로 `claude -p` 를 부른다 (demo 모드는 쓰지 않는다)
RUN npm install -g @anthropic-ai/claude-code

WORKDIR /app
COPY --chown=node:node . .
USER node

ENV STUDIO_MODE=demo HOST=0.0.0.0 PORT=4545
EXPOSE 4545
HEALTHCHECK --interval=30s --timeout=5s CMD node -e "fetch('http://127.0.0.1:'+(process.env.PORT||4545)+'/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["node", "server.js"]
