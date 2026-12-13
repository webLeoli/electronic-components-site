import argparse
import time

from . import crawl, db as dbm, detect, gsc, report, sitemap, tasks
from .config import Config
from .fetch import Robots, get, session
from .llm import BudgetExceeded, Router

STEPS = ["sitemap", "crawl", "gsc", "detect", "llm", "report"]


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def run(args, cfg=None):
    cfg = cfg or Config(args.config)
    steps = args.steps.split(",") if args.steps else STEPS
    unknown = set(steps) - set(STEPS)
    if unknown:
        raise SystemExit(f"未知步骤: {', '.join(unknown)}(可选: {', '.join(STEPS)})")
    cfg.path("db_path").parent.mkdir(parents=True, exist_ok=True)
    conn = dbm.connect(cfg.path("db_path"))
    run_id = dbm.new_run(conn, steps)
    sess = session(cfg)
    router = Router(cfg, conn, run_id)
    brief = None
    log(f"运行 {run_id} 开始,步骤: {', '.join(steps)}")

    if "sitemap" in steps:
        log("读取 sitemap")
        try:
            log(f"sitemap 共 {sitemap.ingest(cfg, conn, sess, run_id, log):,} 个 URL")
        except Exception as e:
            # nothing was written: the previous URL list stays in force
            log(f"sitemap 读取失败,沿用上一次的 URL 清单: {type(e).__name__}: {e}")
        if not dbm.get_meta(conn, "sitemap_run"):
            raise SystemExit("还没有可用的 URL 清单,无法继续")

    if "crawl" in steps:
        log("抽样抓取")
        crawl.crawl(cfg, conn, sess, run_id, salt=time.strftime("%G-W%V"), log=log, limit=args.limit)

    if "gsc" in steps:
        client = gsc.client(cfg)
        if client is None:
            log(f"跳过 Search Console:未设置环境变量 {cfg['gsc']['credentials_env']}")
        else:
            log("拉取 Search Console 数据")
            gsc.pull(cfg, conn, client, run_id, log)
            gsc.inspect(cfg, conn, client, run_id, log)

    if "detect" in steps:
        log("运行检测器")
        try:
            r = get(sess, cfg["site"]["base_url"] + "/robots.txt", timeout=cfg["crawl"]["timeout"])
            robots = Robots(r.text, cfg["site"]["robots_agent"]) if r.status_code == 200 else None
        except Exception as e:
            log(f"robots.txt 读取失败,跳过屏蔽检查: {e}")
            robots = None
        findings = detect.run_all(cfg, conn, run_id, robots)
        log(f"共 {len(findings)} 条发现")

    if "llm" in steps:
        def attempt(name, task):
            # one model task failing must not take the others, or the report, down with it
            try:
                return task()
            except BudgetExceeded as e:
                log(f"模型预算用尽,跳过{name}: {e}")
            except RuntimeError as e:
                log(f"{name}失败,已跳过: {e}")

        attempt("查询意图分类", lambda: tasks.classify_queries(cfg, conn, router, log=log))
        if router.available("weekly_brief"):
            log("生成本周要点")
            brief = attempt("本周要点", lambda: tasks.weekly_brief(conn, router, dbm.latest_run(conn, "findings")))
        else:
            log("跳过本周要点:没有可用的 API key")

    if "report" in steps:
        findings_run = dbm.latest_run(conn, "findings")
        if findings_run:
            log(f"报告已生成: {report.build(cfg, conn, findings_run, brief)}")
        else:
            log("还没有检测结果,先运行 detect 步骤")


def main():
    parser = argparse.ArgumentParser(prog="seo_agent", description="SEO agent(只读阶段)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run", help="采集 → 检测 → 报告")
    p.add_argument("--config", default="config.yaml")
    p.add_argument("--steps", help=f"逗号分隔,默认全部: {','.join(STEPS)}")
    p.add_argument("--limit", type=int, help="最多抓取多少页(调试用)")
    p.set_defaults(func=run)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
