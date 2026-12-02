#if UNITY_EDITOR
using System;
using System.Collections.Generic;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        public void VerifyCouncilTallies(Action<string> report)
        {
            void Check(bool passed, string label)
            {
                if (!passed) throw new InvalidOperationException(label);
                report(label);
            }
            List<CouncilSeat> MakeSeats(params int[] ballots)
            {
                var seats = new List<CouncilSeat>();
                foreach (int ballot in ballots)
                    seats.Add(new CouncilSeat { number = seats.Count + 1, ballot = ballot });
                return seats;
            }

            var lots = new System.Random(471);
            var seats = MakeSeats(1, 0, 1, 1, 0);
            var winner = CountCouncilBallots(seats, lots, out var tied);
            Check(winner == seats[1] && winner.votes == 3 && !tied, "A unique leading candidate receives the verdict");
            seats = MakeSeats(1, 0, 3, 1, 2, 4);
            Check(CountCouncilBallots(seats, lots, out tied) == seats[1], "A plurality can decide a divided village");
            seats = MakeSeats(Abstain, Abstain, Uncast, Abstain, Uncast);
            Check(CountCouncilBallots(seats, lots, out tied) == null && seats.TrueForAll(s => s.ballot == Abstain),
                "Absent ballots become abstentions when the timer expires");
            seats = MakeSeats(1, 0, Abstain, Abstain);
            Check(CountCouncilBallots(seats, lots, out tied) == null && !tied, "Abstaining villagers outnumber both accusations");
            seats = MakeSeats(1, 0, Abstain);
            Check(CountCouncilBallots(seats, lots, out tied) == null && !tied, "An abstention tied with the leaders stays the verdict");
            seats = MakeSeats(1, 0, 1, 0, Abstain);
            int first = 0, second = 0;
            for (int i = 0; i < 256; i++)
            {
                winner = CountCouncilBallots(seats, lots, out tied);
                if (!tied || winner != seats[0] && winner != seats[1])
                    throw new InvalidOperationException("Tie selected a villager outside the lead");
                if (winner == seats[0]) first++; else second++;
            }
            Check(first > 0 && second > 0 && seats[0].votes == 2 && seats[1].votes == 2,
                "Lots can select each tied leader and never select anyone else");
        }
    }
}
#endif
