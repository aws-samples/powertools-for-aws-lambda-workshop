# Maintaining this repository

This repository holds the sample code for the Powertools for AWS Lambda workshops. Today that is one workshop, [Powertools for Agent DevOps: Debug reasoning, not just exceptions](./agent-devops-workshop).

We aren't looking for contributions. If you hit a bug while running the workshop, you can open an issue. Pull requests from outside the maintainer team may be closed without review. The rest of this document is for maintainers.

## Code of Conduct

This project has adopted the [Amazon Open Source Code of Conduct](https://aws.github.io/code-of-conduct).
For more information see the [Code of Conduct FAQ](https://aws.github.io/code-of-conduct-faq) or contact
opensource-codeofconduct@amazon.com with any additional questions or comments.

## Where the workshop lives

The workshop has two homes:

- **Workshop Studio** holds the pages, the Code Editor CloudFormation template, `contentspec.yaml` and the original copy of the sample project, in `sample-opn401/`. Events don't read from GitHub. The Code Editor and the pre-deploy download the project as `sample-opn401.zip` from the Workshop Studio assets bucket.
- **This repository** holds a public copy of that project in `agent-devops-workshop/`, for readers who want the code outside an event.

Make changes in the Workshop Studio repository first. The workshop pages embed code from the project, and the Workshop Studio repository's `tools/code_blocks.py check` verifies that the two still match. Then copy the project here. The copy replaces the whole folder, so files deleted upstream are deleted here too:

```bash
rm -rf agent-devops-workshop && mkdir agent-devops-workshop
git -C <workshop-studio-repo> archive HEAD:sample-opn401 | tar -x -C agent-devops-workshop
```

If you change the project in Workshop Studio, the event still runs the old archive until you upload a new one. The Workshop Studio README describes the order: commit, run `tools/package_assets.sh`, upload the archive, then push.

## Testing

The offline tests make no AWS calls and cover the contracts, the replay harness, the evidence gate, the alarm intake and the Lab 1 to 3 solutions:

```bash
cd agent-devops-workshop
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -r src/requirements.txt
.venv/bin/python -m unittest discover -s tests -v
```

Before an event, also deploy the project to a sandbox account and run the three labs end to end. The [project README](./agent-devops-workshop/README.md) covers deploying and the Amazon Bedrock model access the agent needs.

## Dependencies

`agent-devops-workshop/src/requirements.txt` pins Powertools for AWS Lambda and the Strands Agents SDK to exact versions, because the workshop pages show code, log records and traces from those versions. Dependabot opens a pull request for each new version once a month.

Treat a version bump as a workshop change:

1. Run the offline tests.
2. Run the three labs in a sandbox and compare the output with the pages.
3. Apply the bump in the Workshop Studio repository, upload the new archive, and push.
4. Merge the Dependabot pull request here, or close it if the bump has to wait.

The AWS Distro for OpenTelemetry Lambda layer is pinned per Region in `template.yaml`, outside Dependabot. Check it the same way before an event.

## Repository settings

- CodeQL runs with default setup, limited to Python.
- Dependabot watches the pip dependencies in `agent-devops-workshop/src` and any GitHub Actions.
- Commit messages and pull request titles follow [Conventional Commits](https://www.conventionalcommits.org/).

## Security issue notifications

If you discover a potential security issue in this project we ask that you notify AWS/Amazon Security via our [vulnerability reporting page](http://aws.amazon.com/security/vulnerability-reporting/). Please do **not** create a public github issue.

## Licensing

See the [LICENSE](LICENSE) file for our project's licensing.
