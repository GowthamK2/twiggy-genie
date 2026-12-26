# Twiggy Genie UI source update

Extract the ZIP into the existing `C:\Projects\twiggy-genie\frontend` directory.
Replace the source files and index.html only. The package.json, npm lockfile,
vite.config.ts, TypeScript configuration and ESLint configuration are not included.

The UI expects:
- React + TypeScript + Vite
- lucide-react, react-markdown, remark-gfm
- Vite /api proxy targeting http://127.0.0.1:8001
- the existing Twiggy Genie FastAPI backend

Run npm run build, npm run lint, then npm run dev.
Start the backend separately on port 8001.

Live tool-call event names and genuine token streaming will need an additional
backend integration. The current UI sends ordinary authenticated chat requests
and displays the actual returned execution metrics. Order tracking is polling
every four seconds, not SSE. No fabricated tool calls or order status are used.
City-centre coordinates are approximate defaults for synthetic delivery addresses.
