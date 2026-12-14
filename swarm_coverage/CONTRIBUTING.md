# Contributing

1. Open an issue describing the change.
2. Branch from `main` (`feat/...`, `fix/...`, `docs/...`).
3. Use [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`, `ci:`...).
4. Run `make lint test` and, for ROS 2 changes, `make docker-test`.
5. Open a pull request that references the issue; CI must be green before merging.

If you retrain the policy, run `make train export evaluate` and commit the new
`models/` files together with the regenerated `docs/` results.
