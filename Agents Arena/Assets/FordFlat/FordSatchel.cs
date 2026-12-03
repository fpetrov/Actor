using System;

namespace Actor.Presentation
{
    public enum FordItem
    {
        None, Oil, Bread, Bandage, Flour, Crossbow, Bolt, Snare, WispSalt,
        Resin, Cloth, Copper, Glass, SilverDust, SunPowder, AshSeal, MirrorCharm
    }

    // Five physical pockets. A selection follows its contents when two pockets trade places.
    internal sealed class FordSatchel
    {
        internal const int Size = 5;
        readonly FordItem[] contents = new FordItem[Size];
        readonly int[] counts = new int[Size];
        internal int Active { get; private set; } = -1;
        internal FordItem Equipped => Item(Active);
        internal FordItem Item(int slot) => Valid(slot) ? contents[slot] : FordItem.None;
        internal int Count(int slot) => Valid(slot) ? counts[slot] : 0;
        static bool Valid(int slot) => slot >= 0 && slot < Size;
        internal static int Limit(FordItem item) => item switch {
            FordItem.Crossbow or FordItem.AshSeal => 1, FordItem.Bolt => 12, FordItem.Snare => 3,
            FordItem.SunPowder or FordItem.MirrorCharm => 2,
            FordItem.None => 0, _ => 6 };

        internal void RestorePocket(int slot,FordItem kind,int amount)
        {
            if (!Valid(slot)) return;
            contents[slot]=amount>0?kind:FordItem.None;
            counts[slot]=Math.Min(Math.Max(0,amount),Limit(kind));
        }
        internal void RestoreSelection(int slot) => Active=Count(slot)>0?slot:-1;
        internal void Stow() => Active = -1;
        internal void Select(int slot) => Active = Valid(slot) && counts[slot] > 0 && Active != slot ? slot : -1;
        internal void SelectNext()
        {
            for (int n=1; n<=Size; n++)
            {
                int slot=(Active+n)%Size;
                if (Count(slot)>0) { Active=slot; return; }
            }
            Stow();
        }

        internal int Add(FordItem item, int quantity)
        {
            if (quantity <= 0 || item == FordItem.None) return 0;
            int left = quantity;
            for (int pass=0; pass<2; pass++)
                for (int i=0; i<Size && left>0; i++)
                {
                    if (pass == 0 ? contents[i] != item : counts[i] != 0) continue;
                    int put=Math.Min(left,Limit(item)-counts[i]);
                    contents[i]=item;
                    counts[i]+=put;
                    left-=put;
                }
            return quantity-left;
        }

        internal void CopyFrom(FordSatchel source)
        {
            Array.Copy(source.contents, contents, Size);
            Array.Copy(source.counts, counts, Size);
            Active = source.Active;
        }

        internal int RoomFor(FordItem item)
        {
            if (item == FordItem.None) return 0;
            int room = 0;
            int limit = Limit(item);
            for (int i = 0; i < Size; i++)
                if (counts[i] == 0 || contents[i] == item) room += limit - counts[i];
            return room;
        }

        internal bool CanAdd(FordItem item)
        {
            if (item==FordItem.None) return false;
            for (int i=0;i<Size;i++)
                if (counts[i]==0 || contents[i]==item && counts[i]<Limit(item)) return true;
            return false;
        }

        internal int Total(FordItem item)
        {
            int total=0;
            for (int i=0;i<Size;i++) if (contents[i]==item) total+=counts[i];
            return total;
        }

        internal int RemoveAt(int slot, int wanted)
        {
            if (!Valid(slot) || wanted<=0) return 0;
            int taken=Math.Min(wanted,counts[slot]);
            counts[slot]-=taken;
            if (counts[slot]==0)
            {
                contents[slot]=FordItem.None;
                if (Active==slot) Stow();
            }
            return taken;
        }

        internal bool Take(FordItem item, int wanted)
        {
            if (item==FordItem.None || wanted<1 || Total(item)<wanted) return false;
            if (Equipped==item) wanted-=RemoveAt(Active,wanted);
            for (int i=0;i<Size && wanted>0;i++)
                if (contents[i]==item) wanted-=RemoveAt(i,wanted);
            return true;
        }

        internal void Move(int from,int to)
        {
            if (!Valid(from) || !Valid(to) || from==to || counts[from]==0) return;
            if (contents[from]==contents[to] && counts[to]<Limit(contents[to]))
            {
                bool follow=Active==from;
                int moved=RemoveAt(from,Math.Min(counts[from],Limit(contents[to])-counts[to]));
                counts[to]+=moved;
                if (follow && counts[from]==0) Active=to;
                return;
            }
            (contents[from],contents[to])=(contents[to],contents[from]);
            (counts[from],counts[to])=(counts[to],counts[from]);
            if (Active==from) Active=to;
            else if (Active==to) Active=from;
        }
    }
}
