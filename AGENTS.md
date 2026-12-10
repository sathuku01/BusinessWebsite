# Vercel Deployment Rules

## Environment Setup
- `VERCEL_TOKEN` is pre-configured in the environment (do not overwrite)
- `VERCEL_PROJECT_ID` and `VERCEL_ORG_ID` are set in `.env`
- Project is linked via `.vercel/project.json` (committed to git)

## CLI Usage Rules
1. **Never run `vercel login`** — authentication is handled via `VERCEL_TOKEN`
2. **Never run `vercel link`** — project is pre-linked via `.vercel/project.json`
3. **Use `vercel` CLI commands directly** — they will use the project-scoped token automatically
4. **Preferred: use `npx vercel@latest <command>`** to avoid global install issues

## Fallback: Vercel REST API
If any CLI command fails with `Error: User not found` or authentication errors:

```bash
# List deployments via REST API
curl -H "Authorization: Bearer $VERCEL_TOKEN" \
  "https://api.vercel.com/v6/deployments?projectId=$VERCEL_PROJECT_ID&limit=10"

# Get project info
curl -H "Authorization: Bearer $VERCEL_TOKEN" \
  "https://api.vercel.com/v9/projects/$VERCEL_PROJECT_ID"

# Create deployment
curl -X POST -H "Authorization: Bearer $VERCEL_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"business-website","projectId":"'"$VERCEL_PROJECT_ID"'"}' \
  "https://api.vercel.com/v13/deployments"
```

## Common Commands
```bash
# List recent deployments
vercel ls

# Deploy to preview
vercel deploy

# Deploy to production
vercel deploy --prod

# Pull environment variables
vercel env pull .env.local

# View logs
vercel logs <deployment-url>
```

## Troubleshooting
- If `vercel` commands fail with auth errors, verify `VERCEL_TOKEN` is set: `echo $VERCEL_TOKEN`
- Use the REST API fallback above for critical operations
- Check `.vercel/project.json` has correct `projectId` and `orgId`