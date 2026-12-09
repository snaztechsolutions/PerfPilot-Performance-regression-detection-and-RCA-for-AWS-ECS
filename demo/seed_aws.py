"""Seed the local AWS sandbox: a VPC, an ALB, 20 ECS services and their metrics.

Everything here is created through real boto3 calls against a local AWS API
implementation, so the agent that reads it afterwards is doing real work.
"""
import datetime as dt
import json
import os
import random
import sys

import boto3

REGION = "us-east-1"
CLUSTER = "prod-ecs"

SERVICES = [
    ("checkout-api", 4), ("cart-service", 3), ("catalog-api", 4), ("search-svc", 3),
    ("payments-api", 3), ("inventory-svc", 2), ("notification-svc", 2), ("auth-api", 3),
    ("pricing-svc", 2), ("recommendation-api", 2), ("session-svc", 2), ("shipping-api", 2),
    ("tax-svc", 2), ("fraud-check-api", 2), ("media-svc", 2), ("review-api", 2),
    ("loyalty-svc", 2), ("wishlist-api", 2), ("report-worker", 1), ("email-worker", 1),
]
NO_LB = {"report-worker", "email-worker"}


def c(name):
    return boto3.client(name, region_name=REGION)


def main(load_profile):
    ec2, ecs, elbv2, cw = c("ec2"), c("ecs"), c("elbv2"), c("cloudwatch")

    vpc = ec2.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]["VpcId"]
    subnets = [
        ec2.create_subnet(VpcId=vpc, CidrBlock=f"10.0.{i}.0/24",
                          AvailabilityZone=f"{REGION}{z}")["Subnet"]["SubnetId"]
        for i, z in enumerate(["a", "b"])
    ]
    lb = elbv2.create_load_balancer(Name="prod-alb", Subnets=subnets)["LoadBalancers"][0]
    lb_arn = lb["LoadBalancerArn"]

    ecs.create_cluster(clusterName=CLUSTER)
    created = []
    for name, count in SERVICES:
        td = ecs.register_task_definition(
            family=name,
            containerDefinitions=[{"name": name, "image": f"{name}:latest", "memory": 512}],
        )["taskDefinition"]["taskDefinitionArn"]

        kwargs = dict(cluster=CLUSTER, serviceName=name, taskDefinition=td, desiredCount=count)
        if name not in NO_LB:
            tg = elbv2.create_target_group(
                Name=f"{name[:24]}-tg", Protocol="HTTP", Port=80, VpcId=vpc,
            )["TargetGroups"][0]["TargetGroupArn"]
            elbv2.create_listener(
                LoadBalancerArn=lb_arn, Protocol="HTTP", Port=80,
                DefaultActions=[{"Type": "forward", "TargetGroupArn": tg}],
            )
            kwargs["loadBalancers"] = [
                {"targetGroupArn": tg, "containerName": name, "containerPort": 8080}
            ]
        ecs.create_service(**kwargs)
        created.append(name)

    put_metrics(cw, elbv2, lb_arn, load_profile)
    print(json.dumps({
        "cluster": CLUSTER, "services": len(created),
        "with_load_balancer": len(created) - len(NO_LB),
        "load_balancer": lb_arn.split(":")[-1],
    }, indent=2))


def dim_suffix(arn):
    r = arn.split(":")[-1]
    return r[len("loadbalancer/"):] if r.startswith("loadbalancer/") else r


def put_metrics(cw, elbv2, lb_arn, profile):
    """Publish real datapoints for the last 20 minutes, one per minute."""
    now = dt.datetime.now(dt.timezone.utc).replace(second=0, microsecond=0)
    tgs = {t["TargetGroupName"].replace("-tg", ""): t["TargetGroupArn"]
           for t in elbv2.describe_target_groups(LoadBalancerArn=lb_arn)["TargetGroups"]}
    lb_dim = dim_suffix(lb_arn)

    rng = random.Random(42 if profile == "baseline" else 7)
    hot = "checkout-api"

    for name, _ in SERVICES:
        base_cpu = rng.uniform(6, 30)
        base_mem = rng.uniform(24, 48)
        base_rps = rng.uniform(20, 900)
        base_rt = rng.uniform(0.028, 0.095)
        err = 0
        if profile == "current" and name == hot:
            base_cpu, base_mem, base_rt, err = 47.3, 61.5, 0.243, 3

        data = []
        for m in range(20, 0, -1):
            ts = now - dt.timedelta(minutes=m)
            jitter = lambda v, s=0.12: max(0.0, v * (1 + rng.uniform(-s, s)))
            data.append(("ECS", "CPUUtilization", name, jitter(base_cpu), ts))
            data.append(("ECS", "MemoryUtilization", name, jitter(base_mem), ts))
            if name in tgs:
                data.append(("ALB", "RequestCount", name, round(jitter(base_rps)), ts))
                data.append(("ALB", "TargetResponseTime", name, jitter(base_rt), ts))
                data.append(("ALB", "HTTPCode_Target_5XX_Count", name,
                             err if rng.random() < 0.4 else 0, ts))
                data.append(("ALB", "HTTPCode_Target_4XX_Count", name,
                             rng.choice([0, 0, 0, 1]), ts))

        for chunk_start in range(0, len(data), 20):
            ecs_batch, alb_batch = [], []
            for ns, metric, svc, value, ts in data[chunk_start:chunk_start + 20]:
                if ns == "ECS":
                    ecs_batch.append({
                        "MetricName": metric, "Timestamp": ts, "Value": float(value),
                        "Unit": "Percent",
                        "Dimensions": [{"Name": "ClusterName", "Value": CLUSTER},
                                       {"Name": "ServiceName", "Value": svc}],
                    })
                else:
                    alb_batch.append({
                        "MetricName": metric, "Timestamp": ts, "Value": float(value),
                        "Dimensions": [
                            {"Name": "TargetGroup", "Value": dim_suffix(tgs[svc])},
                            {"Name": "LoadBalancer", "Value": lb_dim},
                        ],
                    })
            if ecs_batch:
                cw.put_metric_data(Namespace="AWS/ECS", MetricData=ecs_batch)
            if alb_batch:
                cw.put_metric_data(Namespace="AWS/ApplicationELB", MetricData=alb_batch)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "current")
