# Hosting CineMood for free

Checked in December 2026. Free plans change often, so confirm the limits before relying on one.

No free platform is truly unlimited. Tailscale comes closest for personal use, because the app runs on your
own Mac.

| Option | Free limits | Catch |
| --- | --- | --- |
| **Tailscale**, running on your Mac | [Unlimited devices, up to 6 people](https://tailscale.com/pricing?plan=personal), non-commercial | The Mac must be on and awake |
| **Neon** (database) + **Render** (app) | Neon: [1 GB per project](https://neon.com/docs/changelog/2026-10-02). Render: [750 hours a month](https://render.com/docs/free) | Sleeps after 15 idle minutes, about a minute to wake. CineMood now needs about 170 MB, plus about 200 MB briefly when a title is added. Most sources say 512 MB of memory; one says 256 MB |
| **Oracle Cloud** server | [2 processors, 12 GB memory](https://linuxiac.com/?p=214114), halved in August 2026 | Most setup, often no capacity, and [idle servers can be reclaimed](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm) |
| **Hugging Face Spaces** | [16 GB memory on paper](https://huggingface.co/docs/hub/en/spaces-overview) | Users report it [now needs a paid plan](https://discuss.huggingface.co/t/free-cpu-basic-quota-is-0-on-new-account/180764) |

Not suitable: Render's own free database, which [expires after 30 days](https://render.com/docs/free).
Supabase's free database [pauses after a week without use](https://neon.com/guides/neon-vs-supabase-free-plan)
and has to be restored by hand.

## Recommendation

- **Mac usually on:** Tailscale. Private, no sleeping, and the data stays at home.
- **Must work with the Mac off:** Neon + Render, after adding a login.

## Before using a public address

- **Add a login.** Without one, anyone with the link can change your ratings and library. Tailscale avoids
  this because only your own devices can connect.
- **Keep it personal.** IMDb's ratings are for personal, non-commercial use only.
