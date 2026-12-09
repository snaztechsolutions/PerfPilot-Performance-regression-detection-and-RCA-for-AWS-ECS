# Perf pipeline infrastructure

This Terraform module owns the infrastructure that used to be created by hand
with PowerShell commands.

## What it manages

- ECS cluster, task definition, service
- ALB, target group, listener (with deletion protection)
- Security groups
- ECR repositories (for both agents)
- AgentCore execution IAM roles
- CircleCI OIDC role permissions
- EKS access entry

## What it does NOT manage

| Resource | Why | How it is created |
|---|---|---|
| EKS cluster | Separate lifecycle, separate team | Console or a separate TF module |
| AgentCore runtimes | They need a container image, which Terraform does not build | `deploy.ps1` |
| `regression-worker` Lambda | Not migrated yet | Manual |

## First run

The resources already exist, so import them before the first apply:

```bash
terraform init
cp terraform.tfvars.example terraform.tfvars   # check the values
chmod +x import.sh && ./import.sh
terraform plan
```

**Read the `plan` output carefully.** If anything is going to be destroyed or
replaced, do not apply: the ARNs would change and you would have to update them
everywhere. Fix the plan first.

Once the plan is clean:

```bash
terraform apply
terraform output circleci_context_values
```

## Day to day

```bash
# after any change
terraform plan
terraform apply

# print the values again
terraform output

# save cost: the ALB and the ARNs are kept
terraform apply -var="desired_count=0"

# bring it back
terraform apply -var="desired_count=1"
```

## One thing to watch

To save cost, **do not delete the ALB**. Scale to `desired_count=0` instead.
Deleting the ALB means:

- the ARN changes
- the CircleCI context has to be updated
- the k6 script has to be updated
- the ECS service has to be recreated

`desired_count=0` only stops the task. The ALB keeps running at roughly
$16/month and comes back in about two minutes.

That is why deletion protection is on by default.

## Deploying the agents

The runtimes are not created by Terraform; each agent has its own script:

```powershell
cd ..\..\agents\cloudwatch-metrics
.\build-push.ps1

cd ..\rca
$env:GITHUB_TOKEN = "ghp_..."
.\deploy.ps1
```

Each one prints an ARN at the end. Put those into the CircleCI context as
`AGENTCORE_RUNTIME_ARN` and `RCA_AGENTCORE_RUNTIME_ARN`.
