# The reading server

One web server answers everybody and also reads the drawings. A reading takes 40 to 65 minutes and up to about 1.5 GB in
helper processes, one runs at a time for all companies, and a release starts it again from the beginning. This page is how
to give the reading to a second service of the same repository.

**Nothing changes until step 3.** Everything hangs on one variable, `PLAN_READING`:

| `PLAN_READING` | The server |
|---|---|
| not set, or `web` | answers people and reads drawings: as today |
| `off` | answers people, puts readings in line and shows how far they are, and never reads |
| `reader` | only reads. One health address, and none of the web app's own jobs: no scheduler, WhatsApp, reminder, billing or mail |

Any other word works as `web`, and the start of the log says `IS NOT KNOWN`.

## Switching it on

Do it when no drawing is being read, and in this order. Between steps 2 and 3 both servers read. That is fine for minutes,
not for days: no reading is taken twice, but a web server that still reads does not know the reading service's hold on the
sheets of a job, so each can have a different file of the same job at once (as when two web servers overlap at a release
today). It also makes its own calls to the paid sheet reader on top, and mails about a reading that went wrong on the
reading service go out only once the web service is `off`.

1. **Release the code** with nothing set. Look that a reading works as before.
2. **Make the reading service.** In the same Railway project, add a service from the same GitHub repository and branch.
   Before its first start:
   - **Start command:** the same as the web service has. If that one has none, leave it empty here too.
   - **Variables:** copy all of the web service's (a shared group is best, so that the two never differ), then add
     `PLAN_READING` = `reader` **on this service only**. It cannot start without `MONGO_URL`, `DB_NAME`, `JWT_SECRET` and
     `APP_BASE_URL`; it cannot read without `QWEN_API_KEY` (with `QWEN_MODEL` and `QWEN_API_BASE`, if the web service has
     them), the `R2_...` ones and those of the text reader for scans (AWS).
   - **Health check path:** `/api/health`.
   - **Public address:** none is needed. Do not give it the web app's address.
   - **Memory:** 8 GB (see below). **Copies (replicas):** 1.
   - Start it. Look at the first lines of its log: `PLAN_READING: this server only reads drawings`.
     **If that line says anything else, stop the service:** it is running as a second web app.
3. **Switch the reading off on the web service:** set `PLAN_READING` = `off` there and let it start again. Its log says
   `PLAN_READING: this server never reads drawings: another one does`.
4. **Look that it works** (next part).
5. **More at once:** give the reading service more copies, one at a time. Two or three are enough to begin with. Do not
   raise `PLAN_RUN_CONCURRENCY` instead: a copy with its own memory cannot take down another one's reading.

## Is it working?

- Start a reading of a job in Takeoff & Model. Within about half a minute the bar moves. Start a second one of another
  company: with one copy it says *"Your drawings are next."*, a third one says *"Your drawings are 2nd in line."*, with a
  time when the time is known.
- The reading service's health address, if it has one, answers
  `{"status": "healthy", "mode": "reader", "reading": 1, "places": 1, "commit": "..."}`. `reading` is how many run on that
  copy. `cannot_read_sheets` names a variable that is missing.
- *"Your drawings are in line. The reading is paused on our side and goes on by itself."* means that **no reading service
  is alive.** Nothing is lost. The operators get a mail (`no reading server`) after ten minutes, and one an hour.
- In the database: `plan_readers` has one row a copy, renewed every 20 seconds; `plan_run_queue` has the readings, with
  `owner` beginning `reader:`.

## Switching back, in one step

**Delete `PLAN_READING` on the web service** (or set it to `web`). When it has started again it reads as today, and takes
what waits in line. Then stop the reading service when it suits; what it was reading goes back in line and starts again
from the beginning. Do not leave both reading for days (see the top of *Switching it on*).

## Releases

- **The web service** can be released at any time: it holds no reading.
- **The reading service is released by the same push, and a release stops its reading.** The sheets already read are kept;
  the reading of the floor plans goes back in line and begins again. This is what every release does today. To avoid it,
  release when `reading` is 0, or turn off automatic deploys on the reading service and deploy it by hand when it is idle.
  Do not leave the two on different versions for days.
- A reading survives ten such releases, then it is stopped and the operators are told.

## What several copies do and do not do

- **One reading is taken by one copy.** The hold lasts 5 minutes and is renewed every 20 seconds. A copy that dies loses
  it, and another one starts that reading again. This does not count against the drawings. After five deaths in a row
  it is stopped all the same, because a set that takes down every copy must not do so for ever.
- **One reading a project, and one file of a project at a time.**
- **Companies take turns.** With two or more copies, one company never has all of them: one is kept for whoever comes next.
  So with two copies and only one company at work, one copy waits. That is on purpose.
- **The paid sheet reader** is asked by one web server for three sheets at a time, and it says when that is too much; the
  server then waits and asks again. There was no other limit. Three copies would have asked for nine at a time. So
  **all copies together** have three calls on their way, whatever their number; the same holds, apart, for the text reader
  of scans. **More copies therefore do not make the reading of the sheets faster,** only the long reading of the floor plans
  after it. To raise it, set `PLAN_SERVICE_CALLS` on the reading service to 4, then 6, and look in its log for
  `the service is busy`. Go back one step when that shows often. The card reader at the gate uses the same account, so a
  number that is too high can slow the gate.
- When the service turns everybody away, each copy finds out for itself: three copies ask three times in a pause, not once.
  A refused call is not billed.

## Memory and the monthly cost

- **8 GB a copy to begin with.** The code gives the heaviest step a helper process only when 4.5 GB is free for it with 2 GB
  kept in reserve. With less it still reads, one page after another, and slower. This is worked out from the code, not
  measured on such a service.
- Look at the memory chart of the reading service after five real readings of large jobs. A top that stays under 5 GB: try
  6 GB. A chart that drops to nothing in the middle of a reading, or `lost` above 0 on a row of `plan_run_queue`: the
  memory ran out; give it more.
- **For the cost** look at the usage page of the Railway project, per service, for *memory* and *CPU*. Memory is there all
  day, also when nothing is read, and once for every copy: compare the first full week with the web service's week before,
  and look whether the web service's own memory went down. Check on your plan how memory is billed, and whether a plan
  limit applies to the size of one service. The paid sheet reader costs the same as before for a set, except that a sheet
  in the middle of being read when a copy dies is asked for again.
- Fewer copies cost less. When the line is mostly empty, go back to one.

## Not certain

The names of the Railway settings above are from memory and were not tried: nothing was made or changed there. How long
Railway waits after its stop signal decides whether a reading is handed back at once (a few seconds are enough) or only
after the 5-minute hold runs out; look for a setting about *draining* and give it 30 seconds or more.
