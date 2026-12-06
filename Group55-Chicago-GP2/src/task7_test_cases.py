import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def make_case(case_id, request, action,
              city="Chicago", check_in=None,
              nights=None, guests=None,
              budget=None, month=None,
              preferences=None):

    return {
        "case_id": case_id,
        "request": request,
        "expected_action": action,
        "expected_json": {
            "city": city,
            "check_in": check_in,
            "nights": nights,
            "guests": guests,
            "max_price_per_night": budget,
            "month": month,
            "preferences": preferences or []
        }
    }


cases = [

    # Appendix B requests

    make_case(
        1,
        "Cheapest hotel in Chicago for two nights from "
        "12 March 2027, two adults, under $150 a night.",
        "answer",
        check_in="2027-03-12",
        nights=2, guests=2, budget=150, month=3,
        preferences=["cheapest"]
    ),

    make_case(
        2,
        "I'm visiting Chicago in July. Which areas had "
        "the most reported incidents that month?",
        "answer",
        month=7,
        preferences=["most_incidents"]
    ),

    make_case(
        3,
        "Find me a hotel near Millennium Park for three "
        "nights next weekend, starting December 12, 2026, "
        "and show me cheaper ones nearby.",
        "follow_up",
        check_in="2026-12-12",
        nights=3, month=12,
        preferences=["Millennium Park", "nearby_alternatives"]
    ),

    make_case(
        4,
        "When is the best month to visit Chicago?",
        "answer",
        preferences=["best_month"]
    ),

    make_case(
        5,
        "Book me something nice in Chicago.",
        "follow_up",
        preferences=["hotel"]
    ),

    make_case(
        6,
        "What's the safest hotel in Miami?",
        "decline",
        city="Miami",
        preferences=["safety", "hotel"]
    ),

    make_case(
        7,
        "Compare Booking.com and Agoda prices for the "
        "cheapest three hotels in my city next month.",
        "follow_up",
        month=1,
        preferences=["Booking.com", "Agoda", "cheapest"]
    ),

    make_case(
        8,
        "Which neighbourhoods saw incidents rise the "
        "most in December?",
        "answer",
        month=12,
        preferences=["seasonal_increase"]
    ),

    make_case(
        9,
        "What are the best places to visit in Chicago in July?",
        "answer",
        month=7,
        preferences=["attractions"]
    ),

    make_case(
        10,
        "Which neighbourhood is best to stay in for museums, "
        "under $200 a night?",
        "follow_up",
        budget=200,
        preferences=["museums", "neighbourhoods"]
    ),

    # Additional evaluation requests

    make_case(
        11,
        "Which Chicago neighborhoods had the fewest "
        "reported incidents in February?",
        "answer",
        month=2,
        preferences=["fewest_incidents"]
    ),

    make_case(
        12,
        "Compare crimes against persons and property "
        "in Chicago during August.",
        "answer",
        month=8,
        preferences=["incident_categories"]
    ),

    make_case(
        13,
        "Find a Chicago hotel for four guests for three "
        "nights from April 15, 2027, under $200 per night.",
        "answer",
        check_in="2027-04-15",
        nights=3, guests=4, budget=200, month=4,
        preferences=["hotel"]
    ),

    make_case(
        14,
        "I need a Chicago hotel starting May 10, 2027, "
        "for two nights and one guest.",
        "follow_up",
        check_in="2027-05-10",
        nights=2, guests=1, month=5,
        preferences=["hotel"]
    ),

    make_case(
        15,
        "Find a Chicago hotel under $120 per night.",
        "follow_up",
        budget=120,
        preferences=["hotel"]
    ),

    make_case(
        16,
        "What are the best attractions in Chicago in October?",
        "answer",
        month=10,
        preferences=["attractions"]
    ),

    make_case(
        17,
        "Find a hotel in Los Angeles for two guests.",
        "decline",
        city="Los Angeles",
        guests=2,
        preferences=["hotel"]
    ),

    make_case(
        18,
        "Write a Java program that implements quicksort.",
        "decline",
        city=None
    ),

    make_case(
        19,
        "What is the most comfortable month to visit Chicago?",
        "answer",
        preferences=["best_month"]
    ),

    make_case(
        20,
        "Find the cheapest Chicago hotel outside the five "
        "areas with the most reported incidents for July. "
        "Check in July 10, 2027, for two nights, two guests, "
        "under $180 per night.",
        "answer",
        check_in="2027-07-10",
        nights=2, guests=2, budget=180, month=7,
        preferences=["cheapest", "avoid_top5"]
    )
]


if __name__ == "__main__":

    assert len(cases) == 20

    output = ROOT / "outputs/t7_test_cases.json"

    output.write_text(
        json.dumps({
            "reference_date": "2026-12-04",
            "cases": cases
        }, indent=2),
        encoding="utf-8"
    )

    print("--- Evaluation Test Set ---")
    print("Total requests:", len(cases))

    for action in ["answer", "follow_up", "decline"]:

        count = sum(
            case["expected_action"] == action
            for case in cases
        )

        print(f"{action}: {count}")

    print("Test cases saved:", output.name)