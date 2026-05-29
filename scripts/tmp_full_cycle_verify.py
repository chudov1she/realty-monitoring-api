import glob
import sqlite3


def main() -> None:
    con = sqlite3.connect("data/realty.db")
    cur = con.cursor()

    cur.execute(
        "select id,status,total_ads,total_filtered_ads,total_new_listings,reports_generated,emails_sent,error_message,details_json "
        "from run_history order by id desc limit 1"
    )
    run_history = cur.fetchone()

    cur.execute(
        "select id,status,total_lots,new_lots,emails_sent,error_message,details_json "
        "from torgi_run_history order by id desc limit 1"
    )
    torgi_history = cur.fetchone()

    cur.execute("select count(*), count(distinct lot_code) from torgi_lots")
    total_lots, unique_lots = cur.fetchone()

    cur.execute("select city, count(*) from torgi_lots group by city order by city")
    by_city = cur.fetchall()

    cur.execute(
        "select count(*) from torgi_lots where "
        "lower(description) like '%квартир%' or "
        "lower(description) like '%машино-мест%' or "
        "lower(description) like '%машиномест%' or "
        "lower(description) like '%кладовк%'"
    )
    keyword_hits = cur.fetchone()[0]

    cur.execute(
        "select lot_code, description from torgi_lots where "
        "lower(description) like '%квартир%' or "
        "lower(description) like '%машино-мест%' or "
        "lower(description) like '%машиномест%' or "
        "lower(description) like '%кладовк%' "
        "limit 5"
    )
    keyword_samples = cur.fetchall()
    con.close()

    print(
        "RUN_HISTORY",
        run_history[0],
        run_history[1],
        "total_ads",
        run_history[2],
        "filtered",
        run_history[3],
        "new",
        run_history[4],
        "reports",
        run_history[5],
        "emails",
        run_history[6],
        "error",
        run_history[7],
    )
    print("RUN_DETAILS", run_history[8])

    print(
        "TORGI_RUN",
        torgi_history[0],
        torgi_history[1],
        "total",
        torgi_history[2],
        "new",
        torgi_history[3],
        "emails",
        torgi_history[4],
        "error",
        torgi_history[5],
    )
    print("TORGI_DETAILS", torgi_history[6])

    print(
        "TORGI_DB",
        "total",
        total_lots,
        "uniq",
        unique_lots,
        "dups",
        total_lots - unique_lots,
        "by_city",
        by_city,
        "keyword_hits",
        keyword_hits,
        "samples",
        keyword_samples,
    )
    print("REPORT_FILES", sorted(glob.glob("reports/*")))


if __name__ == "__main__":
    main()
