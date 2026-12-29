# The reading server

One web server answers everybody and also reads the drawings. A reading takes 40 to 65 minutes and up to about 1.5 GB in
helper processes, one runs at a time for all companies, and a release starts it again from the beginning. This page is how
to give the reading to a second service of the same repository.

Everything hangs on one variable, `PLAN_READING`. While it is set nowhere, nothing changes:

| `PLAN_READING` | The server |
|---|---|
| not set, or `web` | answers people and reads drawings: as today |
| `off` | answers people, puts readings in line and shows how far they are, and never reads |
| `reader` | only reads. One health address, and none of the web app's own jobs: no scheduler, WhatsApp, reminder, billing or mail |
| any other word | **does not start.** The last line of the log says which word it was and which ones there are |

**NEVER PUT `PLAN_READING` INTO A SHARED GROUP OF VARIABLES.** Each service has its own value. Shared, the web service would
become a reader too, and the app would be gone for everybody.

## Switching it on

Do it when no drawing is being read, and in this order. **From step 3 on the new service takes readings;** from step 4 on it
is the only one that does. Between the two both servers read. That is fine for minutes, not for days: no reading is taken
twice, but a web server that still reads does not know the reading service's hold on the sheets of a job, so each can have a
different file of the same job at once (as when two web servers overlap at a release today). It also makes its own calls to
the paid sheet reader on top, and mails about a reading that went wrong on the reading service go out only once the web
service is `off`.

1. **Release the code** with nothing set. Look that a reading works as before.
2. **Look at the web service's settings and write down three things:** its start command (it may have none), its variable
   `PORT` (it may have none), and its health check path. **The health check path of the web service should be `/api/health`.**
   The repository has no file that sets it, so only the Railway page can tell. If it is empty, set it before going on. Why:
   a reader answers "no" (503) on `/api/health`. If the *web* service is ever given `reader` by mistake, Railway then sees
   that the new one is not up and keeps the old one running. With no health check, or with the reader's address there, the
   app would be offline.

   **If the web service has no start command and no `PORT`, do it in this order:** first set `PORT` = `8001` there, then the
   health check path. (It listens on 8001 whatever `PORT` says. A health check that asks on another port never gets an
   answer, and the next release would not come up.) Then **see one release of the web service go through** before going on.
3. **Make the reading service.** In the same Railway project, make an *empty* service, so that nothing starts before it
   is ready. Then, in this order:
   1. **`PLAN_READING` = `reader`, before any other variable and before the first start.** Without it the service is a second
      whole web app, that sends every reminder and message a second time.
   2. `PORT` = `8001`. The container is built from the `Dockerfile`, whose last line always listens on 8001 and does not look
      at `PORT`; Railway asks for the health on `PORT`. The `Procfile`, which does use `$PORT`, is not what runs when there is
      a `Dockerfile`. If the web service has a start command of its own with `$PORT` in it, 8001 is right too.
   3. The web service's other variables. It does not start without `MONGO_URL`, `DB_NAME`, `JWT_SECRET` and `APP_BASE_URL`. It
      takes nothing without `QWEN_API_KEY` (with `QWEN_MODEL` and `QWEN_API_BASE`, if the web service has them) and the
      `R2_...` ones. The text reader for scans needs the AWS ones.
   4. **Start command:** the same as the web service; none if that one has none.
   5. **Health check path:** `/reader/health`. Not `/api/health`: there a reader always says no.
   6. **Public address:** none is needed. Do not give it the web app's address. **Memory:** 8 GB (see below).
      **Copies (replicas):** 1.
   7. **Look once more: `PLAN_READING` is `reader` and `PORT` is `8001`.** Pasting a block of variables can replace the whole
      list, and with it these two.
   8. Now connect it to the same GitHub repository and branch, and let it start. Look at its log for
      `PLAN_READING: this server only reads drawings`. **If that line is not there, stop the service at once.**
      `THIS READER CANNOT READ AND TAKES NOTHING` names what is missing; it leaves all the work to the others until that is
      put right.
4. **Switch the reading off on the web service:** set `PLAN_READING` = `off` there and let it start again. Its log says
   `PLAN_READING: this server never reads drawings: another one does`.
5. **Look that it works** (next part).
6. **More at once:** give the reading service more copies, one at a time. Two or three are enough to begin with. Do not
   raise `PLAN_RUN_CONCURRENCY` instead: a copy with its own memory cannot take down another one's reading.

## Is it working?

- Start a reading of a job in Takeoff & Model. Within about half a minute the bar moves. Start a second one of another
  company: with one copy it says *"Your drawings are next."*, a third one says *"Your drawings are 2nd in line."*, with a
  time when the time is known.
- The reading service answers on `/reader/health` (Railway asks it; from outside only if you gave it an address)
  `{"status": "healthy", "mode": "reader", "reading": 1, "places": 1, "commit": "..."}`. `reading` is how many run on that
  copy. With `cannot_read` it answers 503, names the variable that is missing, and takes nothing.
- *"Your drawings are in line. The reading is paused on our side and goes on by itself."* means that **no reading
  service is there that can read:** none runs, or the ones that run miss a variable. It is said also of a reading that was going on
  when the last one died, once its hold is over (5 minutes). Nothing is lost. The operators get a mail (`no reading server`)
  after ten minutes more, and one an hour.
- In the database: `plan_readers` has one row a copy, renewed every 20 seconds (`ready` false: it takes nothing); `plan_run_queue` has the readings, with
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

The names of the Railway settings above, and that Railway keeps the old version running while the new one says 503 on the
health check path, are from memory and were not tried: nothing was made or changed there. That `PORT` decides where Railway
asks for the health is from memory too. A reader with a *wrong* key (not a missing one) is not found out by its health
address: its readings go wrong and the operators get the usual mail. How long
Railway waits after its stop signal decides whether a reading is handed back at once (a few seconds are enough) or only
after the 5-minute hold runs out; look for a setting about *draining* and give it 30 seconds or more.
