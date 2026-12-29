import React, { useState, useEffect, useRef } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  Pressable,
  ActivityIndicator,
  Linking,
  TextInput,
  Platform,
  Image,
  Modal,
  Alert,
  Switch,
} from 'react-native';
import { useRouter, useLocalSearchParams } from 'expo-router';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { readSiteReadiness, readinessForFilesScreen } from '../../../src/utils/siteDeviceReadiness';
import { uploadEach, errorDetail, batchSummary } from '../../../src/utils/multiUpload';
import { createSending, showSending } from '../../../src/utils/setSending';
import { whenLeaving } from '../../../src/utils/uploadSender';
import useSendingHere from '../../../src/hooks/useSendingHere';
import { sameIdFor } from '../../../src/utils/uploadIdentity';
import { justEnded, readAfterChoice } from '../../../src/utils/readingProgress';
import useSetRun from '../../../src/hooks/useSetRun';
import ReadingProgress from '../../../src/components/ReadingProgress';
import SiteReadinessNotice from '../../../src/components/SiteReadinessNotice';
import SiteVisibilityPanel from '../../../src/components/SiteVisibilityPanel';
import { noteProjectOpened } from '../../../src/utils/adminPlanPrefetch';
import { SafeAreaView } from 'react-native-safe-area-context';
import {
  ArrowLeft,
  Cloud,
  FileText,
  Image as ImageIcon,
  File,
  Download,
  Eye,
  RefreshCw,
  Search,
  Filter,
  Check,
  Clock,
  HardDrive,
  Folder,
  FolderOpen,
  CheckCircle,
  AlertCircle,
  Upload,
  Trash2,
  ChevronLeft,
  ChevronRight,
  Unlink,
  X,
  MoreHorizontal,
} from 'lucide-react-native';
import * as DocumentPicker from 'expo-document-picker';
import AnimatedBackground from '../../../src/components/AnimatedBackground';
import { GlassCard, StatCard, IconPod } from '../../../src/components/GlassCard';
import GlassButton from '../../../src/components/GlassButton';
import GlassInput from '../../../src/components/GlassInput';
import SyncIconButton from '../../../src/components/SyncIconButton';
import { SoftBox, SoftPebble } from '../../../src/components/SoftPanel';
import { GlassSkeleton } from '../../../src/components/GlassSkeleton';
import OfflineNotice from '../../../src/components/OfflineNotice';
import { useToast } from '../../../src/components/Toast';
import { useAuth, isCompanyAdmin } from '../../../src/context/AuthContext';
import { dropboxAPI, projectsAPI, planToolsAPI, isRefusal } from '../../../src/utils/api';
import { canUsePlanTools, canRunPlanReading } from '../../../src/utils/planTools';
import { filesById, anyReading, namesSaid } from '../../../src/utils/drawingFiles';
import { DrawingFileState } from '../../../src/components/DrawingFiles';
import { settleFetch } from '../../../src/utils/offlineState';
import { mayCacheList } from '../../../src/utils/dropboxSyncState';
import {
  UNFILED, folderLabel, groupByFolder, collidingNames, isColliding,
  treeHeadline, COLLISION_NOTE, LISTED_TWICE_NOTE, GONE_FROM_DROPBOX_NOTE,
} from '../../../src/utils/dropboxTree';
import {
  listCachedDocs, cachedDocName, freeDiskBytes, cacheDocFile, sweepDocCache,
  getCachedDocFile,
} from '../../../src/utils/docCache';
import {
  readinessOf, saveQueue, megabytes, hasRoomFor,
  READY_UNCHECKED, READY_ALL, READY_PARTIAL, READY_NONE,
} from '../../../src/utils/offlineReadiness';
import { cacheProject, readCachedProject } from '../../../src/utils/projectCache';
import { useCover } from '../../../src/hooks/useCover';
import {
  cacheDocList,
  readCachedDocList,
  peekCachedDocList,
  dropCachedDocList,
  ensureCachedDocFile,
  warmDocCache,
} from '../../../src/utils/docCache';
import { spacing, borderRadius, typography } from '../../../src/styles/theme';
import { semantic, chrome, withAlpha } from '../../../src/styles/semanticColors';
import { useTheme } from '../../../src/context/ThemeContext';

import PDFViewer from '../../../src/components/PDFViewer';
import { useT } from '../../../src/i18n';
import {
  openSignedDownload, startNativeDownload, shareDownloadedFile,
} from '../../../src/utils/fileDownload';
import { saveToAndroidDownloads } from '../../../src/utils/saveToDownloads';
import {
  downloadSource, downloadFraction, signedUrlErrorKey,
} from '../../../src/utils/fileDownloadPlan';
import HeaderBrand from '../../../src/components/HeaderBrand';
import ScanNotice from '../../../src/components/ScanNotice';
import ConfirmDialog from '../../../src/components/ConfirmDialog';
import { backOr } from '../../../src/utils/goBack';

const DROPBOX_BLUE = '#0061FF';
// The same brand blue, lifted just enough to clear the 3:1 icon floor on the dark theme's navy surfaces (#0061FF is 2.4:1 there).
const DROPBOX_BLUE_ON_DARK = '#4D8DFF';

const extOf = (filename) => String(filename || '').split('.').pop()?.toLowerCase() || '';
// PDFs are the only type with an offline story — everything else is handed to
// another app via a REMOTE url and cannot open without a connection.
const isPdf = (filename) => extOf(filename) === 'pdf';

// The on-disk name for a file row. Built through docCache so the strip and the
// cache cannot disagree about what "saved" means.
const nameOfFile = (f) => cachedDocName(f?.id || f?._id, f?.cache_version ?? 0);

/**
 * PAGE ONE OF A PLAN, IN THE LIST ROW.
 *
 * THE COST THIS REMOVES. The row draws a document icon, identical for every
 * sheet in the set, so the only way to find out which sheet a row is is to
 * open it — and an open costs the CP 20-30 seconds. Picking wrong costs it
 * twice. The image itself has existed all along: the indexer renders every
 * page at 250 DPI and stores it in R2, and nothing has ever served one here.
 *
 * FALLS BACK TO THE ICON, ALWAYS. No thumbnail for this file, no id to build a
 * url from, no token, a 404, a decode failure — every one of them renders
 * exactly what the row renders today. A list row must not be able to break
 * because a picture did.
 *
 * NOT A PLACEHOLDER RECTANGLE while loading. The icon IS the placeholder, and
 * it is the correct answer for most of these states anyway; swapping it for a
 * grey box would make a plan with no thumbnail look like one that failed.
 */
function PlanThumb({ projectId, fileId, cacheVersion, fallback, style }) {
  const [source, setSource] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setFailed(false);
    setSource(null);
    if (!projectId || !fileId) return undefined;
    (async () => {
      // ── THE DEVICE'S OWN COPY FIRST, AND THAT IS THE WHOLE POINT ────────
      //
      // The prefetch pulls page one of every plan onto the device precisely so
      // a sheet can be identified with no signal. Reaching for the network
      // first would make that work invisible: offline, every row would fall
      // back to the blank icon the thumbnail exists to replace, which is the
      // failure exactly where it matters most.
      //
      // No token, no headers, no request — a `file://` uri an <Image> renders
      // from disk.
      try {
        const local = await getCachedDocFile(fileId, cacheVersion ?? 0, 'jpg');
        if (cancelled) return;
        if (local) { setSource({ uri: local }); return; }
      } catch (_e) { /* fall through to the network */ }

      // ON THE WEB AN <Image> CANNOT CARRY THE HEADER: every row asked, was refused, and showed the icon anyway.
      if (Platform.OS === 'web') return;

      let token = null;
      try { token = await AsyncStorage.getItem('blueview_token'); } catch (_e) { token = null; }
      if (cancelled || !token) return;
      const base = process.env.EXPO_PUBLIC_API_URL || 'https://api.levelog.com';
      // THE TOKEN GOES IN A HEADER, NEVER THE QUERY STRING. `/content` accepts
      // `?token=` because an <iframe> cannot set headers; an <Image> can, and a
      // url with a live bearer in it ends up in caches and logs.
      setSource({
        uri: `${base}/api/projects/${projectId}/files/${fileId}/thumbnail`,
        headers: { Authorization: `Bearer ${token}` },
      });
    })();
    return () => { cancelled = true; };
  }, [projectId, fileId, cacheVersion]);

  if (failed || !source) return fallback;
  return (
    <Image
      source={source}
      style={style}
      resizeMode="cover"
      accessibilityIgnoresInvertColors
      onError={() => setFailed(true)}
    />
  );
}

// File type icons and colors
const getFileTypeInfo = (filename) => {
  const ext = filename.split('.').pop()?.toLowerCase();
  
  const typeMap = {
    pdf: { icon: FileText, color: semantic.neutral, label: 'PDF' },
    doc: { icon: FileText, color: chrome.brand, label: 'DOC' },
    docx: { icon: FileText, color: chrome.brand, label: 'DOCX' },
    xls: { icon: FileText, color: semantic.neutral, label: 'XLS' },
    xlsx: { icon: FileText, color: semantic.neutral, label: 'XLSX' },
    png: { icon: ImageIcon, color: chrome.brand, label: 'PNG' },
    jpg: { icon: ImageIcon, color: chrome.brand, label: 'JPG' },
    jpeg: { icon: ImageIcon, color: chrome.brand, label: 'JPEG' },
    gif: { icon: ImageIcon, color: chrome.brand, label: 'GIF' },
    dwg: { icon: File, color: semantic.neutral, label: 'DWG' },
    dxf: { icon: File, color: semantic.neutral, label: 'DXF' },
  };

  // `colors` is not in scope here — this helper is module-level, not a
  // component. semantic.neutral IS colors.text.muted (a getter over the
  // active theme), and is what every neutral entry in typeMap above already
  // uses, so the unknown-extension fallback now renders what it always
  // meant to rather than throwing.
  return typeMap[ext] || { icon: File, color: semantic.neutral, label: ext?.toUpperCase() || 'FILE' };
};

// Format file size
const formatFileSize = (bytes) => {
  if (!bytes) return 'Unknown size';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
};

export default function ProjectFilesScreen() {
  const { colors, isDark } = useTheme();
  const s = buildStyles(colors, isDark);
  const router = useRouter();
  const { id: projectId } = useLocalSearchParams();
  const { user, isAuthenticated, isLoading: authLoading } = useAuth();
  const toast = useToast();

  // The saved list, from the first drawing on where it can be read at once: no empty page first.
  const [saved0] = useState(() => peekCachedDocList(`plans:${projectId}`));
  const [loading, setLoading] = useState(!saved0.length);
  const [syncing, setSyncing] = useState(false);
  // Folder link + site-device visibility live in a sheet, not on the page.
  const [showSettings, setShowSettings] = useState(false);
  const [project, setProject] = useState(null);
  const [files, setFiles] = useState(saved0);
  // WHAT IS ACTUALLY ON THE DISK. Re-read rather than remembered: a stored
  // "saved" flag goes stale the moment a drawing changes in Dropbox and bumps
  // its cache_version, and the strip would then promise something untrue at the
  // exact moment it matters.
  const [cachedNames, setCachedNames] = useState(new Set());
  const [savingAll, setSavingAll] = useState(false);
  const [saveProgress, setSaveProgress] = useState({ done: 0, total: 0, failed: 0 });
  const [answered, setAnswered] = useState(null);      // true: the files on show are the server's; false: it refused
  useCover(user && (user.id || user._id), projectId, 'files', !answered ? answered : !files.length ? false : {
    title: project?.name, page: 'Files', cards: files.slice(0, 8).map((f) => ({ h: f?.name })),
  });
  const [searchQuery, setSearchQuery] = useState('');
  const [filterType, setFilterType] = useState('all'); // all, pdf, image, document
  const [lastSynced, setLastSynced] = useState(null);
  const [syncStatus, setSyncStatus] = useState('idle'); // idle, syncing, success, error
  const [pdfViewerVisible, setPdfViewerVisible] = useState(false);
  const [selectedPdfFile, setSelectedPdfFile] = useState(null);
  // The upload goes on when this screen is left, so "uploading" is asked of the phone and not of the screen.
  const here = useSendingHere(projectId);
  const [preparing, setUploading] = useState(false);
  const uploading = preparing || !!(here && here.files);
  const [fileToDelete, setFileToDelete] = useState(null);
  const [deleting, setDeleting] = useState(false);
  // The one native download in flight: { name, written, expected, cancel }.
  const [download, setDownload] = useState(null);
  const tDl = useT('fileDownload');
  const tUp = useT('multiUpload');
  // 'ok' | 'offline' | 'error'. This screen used to swallow the failure with
  // `.catch(() => [])`, which rendered a silent blank plan list.
  const [fetchState, setFetchState] = useState('ok');
  const offline = fetchState === 'offline';

  // ── Linking lives on THIS screen now ───────────────────────────────────
  // dropbox-settings.jsx was a second screen for one field. Plans and
  // documents were never two things -- they are one Dropbox tree -- and the
  // folder that tree comes from is not a separate subject from the tree.
  //
  // LINKED-NESS IS `bool(project.dropbox_folder_path)` AND NOTHING ELSE.
  // There is no `dropboxEnabled` state here. The old screen carried one, fed
  // by a Switch, which made linked-ness a thing the UI remembered as well as a
  // thing the server stored -- two sources of truth for one field, with the
  // Switch's off-position quietly meaning "unlink". `dropbox_enabled` and
  // `dropbox_folder` on the project document are dead in the same way: written
  // once by create_project, read by three screens, never written again.
  const [showFolderPicker, setShowFolderPicker] = useState(false);
  const [folders, setFolders] = useState([]);
  const [currentPath, setCurrentPath] = useState('');
  const [loadingFolders, setLoadingFolders] = useState(false);
  const [linking, setLinking] = useState(false);
  const [confirmUnlink, setConfirmUnlink] = useState(false);
  const [unlinking, setUnlinking] = useState(false);

  // Site-device visibility lives in <SiteVisibilityPanel>, which loads and
  // saves its own state (a folder switch, then per-file switches inside it).

  /**
   * THE ONE ROLE PREDICATE ON THIS SCREEN. Every admin-gated control below
   * uses this and nothing else.
   *
   * IT MATCHES `get_admin_user`, which is what actually authorises the
   * endpoints these controls call. That gate used to read
   *
   *     if current_user.get("role") not in ["admin", "owner"]:
   *
   * and the second member was not a rank: every self-serve signup received it.
   * The role is retired on both sides. `isCompanyAdmin` is the same question
   * the server's `is_company_admin` asks, including the part that admits the
   * platform operator on his flag rather than on any role string.
   *
   * THREE PREDICATES USED TO LIVE IN THIS FILE and they disagreed in the worst
   * possible direction. `canDelete` and the per-row delete button were the wide
   * form; the Upload/Sync action bar was `role === 'admin'`. So an owner could
   * DELETE a file and could not UPLOAD one — the narrow guard sat on the safe
   * controls and the wide guard on the destructive one. That split predates the
   * one-screen redesign; it is closed here rather than carried forward.
   */
  const isAdmin = isCompanyAdmin(user);
  const linkedFolder = project?.dropbox_folder_path || null;

  // WHAT EACH DRAWING SAYS ABOUT ITSELF: reading, read, or why not. Admin and PM
  // only (the server's gate); asked again every 10 seconds while one is being read.
  const [drawings, setDrawings] = useState(null);
  const [drawingsAsk, setDrawingsAsk] = useState(0);
  const seesDrawings = canUsePlanTools(user);
  useEffect(() => {
    if (!seesDrawings || !projectId) return undefined;
    let live = true;
    planToolsAPI.drawingFiles(projectId).then((d) => { if (live) setDrawings(d); })
      // no answer: what is shown stays, and it is asked again
      .catch(() => { if (live) setDrawings((d) => ({ ...d, unanswered: true })); });
    return () => { live = false; };
  }, [projectId, seesDrawings, files, drawingsAsk]);
  useEffect(() => {
    if (!anyReading(drawings) && !(drawings && drawings.unanswered)) return undefined;
    const t = setTimeout(() => setDrawingsAsk((n) => n + 1), 10000);
    return () => clearTimeout(t);
  }, [drawings]);
  const drawingOf = filesById(drawings);

  // THE PROGRESS OF THE WHOLE SET, the same bar as on Takeoff & Model. And the choice beside Upload: read the drawings
  // (lists, 3D building, problems, questions) by itself when every file is in. On by default only for a job that was
  // never read; a job with results is read again only when a person says so.
  const setRun = useSetRun(projectId, seesDrawings);
  // it ended: which drawings the numbers come from may be others now, so each one is asked for its words again
  const wasLive = useRef(false);
  useEffect(() => {
    if (wasLive.current && !setRun.live) setDrawingsAsk((n) => n + 1);
    wasLive.current = setRun.live;
  }, [setRun.live]);
  const [readChoice, setReadChoice] = useState(null);        // null = nobody touched the switch
  const mayRead = canRunPlanReading(user);
  // files added to a run that reads its drawings are read with them: nothing to choose until it ends
  const readsAlready = setRun.live && !!setRun.run.reads_after;
  const readAfter = mayRead && (readsAlready || (readChoice ?? setRun.readBefore === false));
  const readWords = readAfterChoice({ on: readAfter, choice: readChoice, readBefore: setRun.readBefore, asked: setRun.asked });

  // the list did not load (the phone was locked, or without a signal) and the server answers again: it is asked for
  // once more. And a file that came or went on another phone is seen here too.
  const reached = fetchState !== 'ok' && !uploading ? setRun.answers : 0;
  const filesHere = (setRun.run && setRun.run.files_here) ?? null;
  useEffect(() => { if (reached || (filesHere != null && !uploading)) fetchFiles({ quiet: true }); }, [reached, filesHere]);  // eslint-disable-line react-hooks/exhaustive-deps
  // sent from another phone: the list here follows
  const noneYet = setRun.live && !uploading && fetchState === 'ok' && files.length === 0 ? setRun.run.computed_at : null;
  useEffect(() => { if (noneYet) fetchFiles({ quiet: true }); }, [noneYet]);  // eslint-disable-line react-hooks/exhaustive-deps

  // sent by this phone from a screen that was left since: the list here follows, file by file
  const landed = (here && here.landed) || 0;
  const landedWas = useRef(landed);
  useEffect(() => {
    if (landedWas.current === landed) return;
    landedWas.current = landed;
    if (!preparing) fetchFiles({ quiet: true });
  }, [landed]);  // eslint-disable-line react-hooks/exhaustive-deps

  const scopeKey = `plans:${projectId}`;

  // Redirect if not authenticated
  useEffect(() => {
    if (!authLoading && !isAuthenticated) {
      router.replace('/login');
    }
  }, [isAuthenticated, authLoading]);

  // Fetch data
  useEffect(() => {
    if (isAuthenticated && projectId) {
      fetchData();
    }
  }, [isAuthenticated, projectId]);

  /* ── WHAT THIS DEVICE ACTUALLY HOLDS, ON THE SCREEN WHERE HE LOOKS ───────
   *
   * He decides whether to walk into a basement while standing on this list.
   * That is where the answer belongs — not behind a tap, and not in a spinner
   * once the signal has already gone.
   *
   * TWO SEPARATE FACTS, and conflating them is the failure this closes:
   *
   *   the BANNER   whether the set as a whole can be relied on away from
   *                signal. It already knows how to say "still saving", "out
   *                of date", and — since the tablet fix — "full and stopped".
   *   the ROWS     WHICH sheets are not here. Without this, "download what
   *                fits" is the same dishonesty in a smaller form: he learns
   *                a sheet is missing from a spinner instead of from the list.
   *
   * ONLY ROWS THE DEVICE HAS GIVEN UP ON ARE MARKED. A sheet still queued is
   * not missing, it is arriving, and marking it would teach him to read past
   * the marker on the one that matters.
   */
  const [held, setHeld] = useState({ readiness: null, absent: null });

  useEffect(() => {
    if (!projectId) return undefined;
    let cancelled = false;
    // The ordering hint for the prefetch walk: an interrupted phone should
    // hold the projects he actually opens.
    noteProjectOpened(projectId).catch(() => {});
    readSiteReadiness(projectId)
      .then((r) => {
        if (cancelled) return;
        const ids = Array.isArray(r?.absentIds) ? r.absentIds : [];
        setHeld({ readiness: r, absent: ids.length ? new Set(ids) : null });
      })
      .catch(() => { if (!cancelled) setHeld({ readiness: null, absent: null }); });
    return () => { cancelled = true; };
  }, [projectId]);

  /**
   * Write-through: a list read refreshes the offline copy — UNLESS a sync is
   * in flight, in which case what we just read may not be the whole list.
   *
   * THIS IS THE DEFECT EVERYTHING ELSE IN THIS CHANGE EXISTS FOR.
   * POST /sync-dropbox returns as soon as the background task is SCHEDULED, so
   * the read that follows it catches the sync partway through. Caching that
   * gave the CP a saved-for-offline list that was a strict SUBSET of the
   * project, and he found out in a cellar.
   *
   * WHY NOT THE OBVIOUS HEURISTIC — "don't replace a longer list with a
   * shorter one"? Because a shorter list is often CORRECT. Files are deleted
   * from Dropbox, folders get re-pointed, the site-device allow-list changes.
   * A rule that refuses to shrink would pin deleted drawings on a device for
   * ever and call it caching. Length cannot tell "halfway through a sync" from
   * "there are genuinely fewer files now" — only the sync knows, so the sync is
   * asked.
   *
   * THE BYTES ARE STILL WARMED EITHER WAY. The files in a partial list are real
   * files; pulling them down early is useful and costs nothing. It is only the
   * LIST — the thing that decides what the CP believes he has — that waits.
   */
  /** Re-read the disk. Cheap: one directory listing, not a stat per file. */
  const refreshCachedNames = async () => {
    try { setCachedNames(await listCachedDocs()); } catch (_e) { /* reads as none */ }
  };

  /**
   * SAVE ALL — the control that makes a promise.
   *
   * The background warm stays, and it is useful, but it can never tell the CP
   * he is ready because it never knew it was asked. He is deciding whether to
   * walk into a cellar; only an action he took, with a definite answer, can
   * support that decision.
   *
   * UNCAPPED, unlike the background warm's limit of 15. If he asked for all of
   * them he gets all of them.
   */
  const handleSaveAll = async () => {
    if (savingAll) return;
    const queue = saveQueue({ files, cachedNames, nameOf: nameOfFile });
    if (queue.length === 0) return;

    // ROOM CHECKED BEFORE THE FIRST BYTE, not on file 9 of 15. `null` means the
    // device would not say, and an unknown must not block him.
    const needed = queue.reduce((n, f) => n + (Number(f?.size) || 0), 0);
    const room = hasRoomFor(needed, await freeDiskBytes());
    if (room === false) {
      toast.error(
        'Not enough space',
        `Saving these plans needs about ${megabytes(needed)} MB and this device is nearly full. Free some space and try again.`,
      );
      return;
    }

    setSavingAll(true);
    setSaveProgress({ done: 0, total: queue.length, failed: 0 });
    let done = 0;
    let failed = 0;
    for (const f of queue) {
      const got = await cacheDocFile({
        fileId: f.id || f._id,
        cacheVersion: f.cache_version ?? 0,
        remoteUrl: f.r2_url || f.directUrl,
        // The length the listing already gave us, so a transfer cut short on
        // site wifi is rejected instead of saved as a plan that opens blank.
        expectedSize: f?.size,
      });
      if (got) done += 1; else failed += 1;
      setSaveProgress({ done, total: queue.length, failed });
      // Re-read as it goes, so the per-row marks fill in while he watches
      // rather than all at the end.
      await refreshCachedNames();
    }
    setSavingAll(false);

    if (failed === 0) {
      toast.success('Saved', `${done} plan${done === 1 ? '' : 's'} saved on this device.`);
    } else {
      toast.error(
        'Some plans did not save',
        `${done} saved, ${failed} failed. Tap Save for offline again to retry just those.`,
      );
    }
  };

  const adoptFiles = (list, { mayCache = true } = {}) => {
    const arr = Array.isArray(list) ? list : [];
    setFiles(arr);
    setFetchState('ok');
    if (mayCache) {
      cacheDocList(scopeKey, arr);
      // HOUSEKEEPING, ONLY BEHIND A LIST WE JUST TRUSTED ENOUGH TO STORE.
      // Removes superseded versions ({id}.1.pdf once {id}.2.pdf lands) and
      // files no project's list mentions any more. Keyed on the union of ALL
      // cached lists, because the cache directory is flat and shared -- see
      // sweepDocCache. Fire-and-forget: a failed sweep must not disturb the
      // screen, and it resolves every ambiguity toward keeping.
      sweepDocCache().then(refreshCachedNames).catch(() => {});
    }
    // Fire-and-forget byte warm — the plans land on disk while there is signal.
    // Then re-read the disk so the strip reflects what the warm achieved rather
    // than what it attempted.
    warmDocCache(arr.filter((f) => isPdf(f?.name)), { limit: 15 })
      .then(refreshCachedNames)
      .catch(() => {});
    refreshCachedNames();
  };

  const fetchData = async () => {
    if (!saved0.length) setLoading(true);

    // Cache-FIRST so the plan list is on screen before the network is tried.
    //
    // AND DROP THE SPINNER HERE. The whole screen body is gated on `loading`,
    // so painting the cached list while `loading` is still true paints it
    // behind a spinner: offline, the CP watched the spinner for the full
    // socket timeout and only then saw plans that had been in hand the entire
    // time. The list is real the moment it is read — say so. Same order as
    // site/logbooks.jsx.
    const cached = await readCachedDocList(scopeKey);
    if (cached.length) {
      setFiles(cached);
      setLoading(false);
    }

    const [projRes, filesRes] = await Promise.all([
      settleFetch(() => projectsAPI.getById(projectId)),
      settleFetch(() => dropboxAPI.getProjectFiles(projectId)),
    ]);
    // Refused, or the job is gone: the saved list is not this person's to see any more.
    const refused = isRefusal(projRes.error);
    if (refused) { setFiles([]); setProject(null); dropCachedDocList(scopeKey); setAnswered(false); }

    // The project document carries the sync summary, so whichever copy we end
    // up using is the one that decides whether the list may be cached.
    let effectiveProject = null;
    if (projRes.status === 'ok' && projRes.data) {
      effectiveProject = projRes.data;
      setProject(projRes.data);
      setLastSynced(projRes.data?.dropbox_last_synced);
      cacheProject(projRes.data);
    } else {
      // Prefer the cached project over a blind re-fetch — the header name and
      // `dropbox_folder_path` (which picks the empty state below) come from it.
      const cachedProject = await readCachedProject(projectId);
      if (cachedProject) {
        effectiveProject = cachedProject;
        setProject(cachedProject);
        setLastSynced(cachedProject?.dropbox_last_synced);
      }
    }

    if (filesRes.status === 'ok' && !refused) {
      setAnswered(true);
      adoptFiles(filesRes.data, {
        mayCache: mayCacheList(effectiveProject?.dropbox_sync),
      });
    } else {
      // KEEP the cached list. The old `.catch(() => [])` here is exactly the
      // silent blank this screen is being fixed for.
      console.error('Failed to fetch data:', filesRes.error);
      setFetchState(filesRes.status);
    }

    if (isAdmin && effectiveProject?.dropbox_folder_path) {
    }

    setLoading(false);
  };

  const handleSync = async () => {
    setSyncing(true);
    setSyncStatus('syncing');
    try {
      // sync-dropbox returns as soon as the background task is scheduled, and
      // carries the recursive Dropbox count with it. The list read below is
      // therefore a MID-SYNC read: it is what we hold right now, not the result
      // of the sync. Say the target rather than implying the copy is complete.
      await dropboxAPI.syncProject(projectId);
      const filesData = await dropboxAPI.getProjectFiles(projectId);
      // NOT CACHED, AND NO RECORD NEEDS CONSULTING: we started the sync one
      // line ago, so this read is mid-sync by construction. Asking the server
      // would only race its own stamp.
      adoptFiles(filesData, { mayCache: false });
      setLastSynced(new Date().toISOString());
      setSyncStatus('success');
      // No pop-up: the sync button spins while this runs and turns green when it
      // is done. (The copy from Dropbox carries on in the background and the list
      // fills in as files arrive.)
    } catch (error) {
      console.error('Failed to sync:', error);
      setSyncStatus('error');
      toast.error('Sync Error', error.response?.data?.detail || 'Could not sync files');
    } finally {
      setSyncing(false);
      setTimeout(() => setSyncStatus('idle'), 3000);
    }
  };

  // ── Folder picker ──────────────────────────────────────────────────────
  const fetchFolders = async (path = '') => {
    setLoadingFolders(true);
    try {
      const foldersData = await dropboxAPI.getFolders(path);
      setFolders(Array.isArray(foldersData) ? foldersData : []);
      setCurrentPath(path);
    } catch (error) {
      console.error('Failed to fetch folders:', error);
      toast.error('Error', 'Could not load Dropbox folders');
      setFolders([]);
    } finally {
      setLoadingFolders(false);
    }
  };

  const openFolderPicker = () => {
    setShowFolderPicker(true);
    fetchFolders(linkedFolder || '');
  };

  // The settings sheet is a Modal, and iOS will not stack a second Modal on a
  // closing first one: let the sheet go, then open the next thing.
  const afterClosingSettings = (fn) => {
    setShowSettings(false);
    setTimeout(fn, 280);
  };

  /**
   * THE CLASS, NOT THE ONE CONTROL. '' and '/' both mean "the whole Dropbox"
   * to link_dropbox_to_project, and the sync lists RECURSIVELY -- so a root
   * link copies every file the company owns into one project. The picker has
   * no control at depth 0, and this guard means a new call site cannot
   * reintroduce one by passing a falsy path.
   */
  const handleSelectFolder = async (folderPath) => {
    const target = (folderPath || '').trim();
    if (!target || target === '/') {
      toast.error('Pick a folder', 'A project cannot be linked to all of Dropbox.');
      return;
    }
    setLinking(true);
    try {
      await dropboxAPI.linkToProject(projectId, target);
      setProject((p) => (p ? { ...p, dropbox_folder_path: target } : p));
      setShowFolderPicker(false);
      toast.success('Linked', `This project now reads from ${target}.`);
      handleSync();
    } catch (error) {
      console.error('Failed to link folder:', error);
      toast.error('Error', error.response?.data?.detail || 'Could not link folder');
    } finally {
      setLinking(false);
    }
  };

  /**
   * UNLINK IS ITS OWN CONTROL, AND IT SENDS null.
   *
   * It used to be the off-position of a Switch labelled "Enable Dropbox",
   * which is not a label for deleting a link. It also has to send null and
   * nothing else: link_dropbox_to_project reads null as "unlink" but reads ''
   * and '/' as "link to the ROOT of the Dropbox scope", so the value that
   * looks most like clearing a field is the one that links the project to the
   * company's entire Dropbox.
   *
   * What it does and does not delete is stated on the dialog, not here, because
   * the person pressing it is the one who needs to know.
   */
  const handleUnlink = async () => {
    setUnlinking(true);
    try {
      await dropboxAPI.linkToProject(projectId, null);
      setProject((p) => (p ? { ...p, dropbox_folder_path: null } : p));
      // The site-device folder state moved into <SiteVisibilityPanel> (#1048);
      // the two setters left here no longer existed, so a successful unlink
      // threw and reported "Could not unlink the folder".
      setConfirmUnlink(false);
      toast.success('Unlinked', 'This project no longer reads from Dropbox.');
    } catch (error) {
      console.error('Failed to unlink:', error);
      toast.error('Error', error.response?.data?.detail || 'Could not unlink the folder');
    } finally {
      setUnlinking(false);
    }
  };

  const fetchFiles = async ({ quiet = false } = {}) => {
    const r = await settleFetch(() => dropboxAPI.getProjectFiles(projectId));
    if (r.status === 'ok') {
      adoptFiles(r.data);
    } else if (!quiet) {
      // Keep the list that is already on screen; a refresh that fails must not
      // erase the plans the user can still see.
      console.error('Failed to refresh files:', r.error);
      setFetchState(r.status);
    }
  };

  // One picked PDF as the upload's form body. On web, expo-document-picker
  // exposes the native File via `file.file` -- prefer that over
  // `fetch(file.uri).blob()`, which adds a hop and fails silently if the blob
  // URL was revoked.
  const formDataFor = async (file) => {
    const name = file.name || 'file.pdf';
    const formData = new FormData();
    if (Platform.OS === 'web') {
      let blob = file.file;  // native File instance if available
      if (!blob) {
        if (!file.uri) {
          throw new Error('Web upload: no file.file or file.uri provided by picker');
        }
        try {
          const resp = await fetch(file.uri);
          if (!resp.ok) throw new Error(`fetch(${file.uri}) returned ${resp.status}`);
          blob = await resp.blob();
        } catch (fetchErr) {
          throw new Error(`Could not read picked file: ${fetchErr.message || fetchErr}`);
        }
      }
      if (!blob || (blob.size === 0)) {
        throw new Error('Picked file is empty (0 bytes)');
      }
      formData.append('file', blob, name);
    } else {
      formData.append('file', { uri: file.uri, name, type: 'application/pdf' });
    }
    return formData;
  };

  const handleUploadFile = async () => {
    try {
      // SEVERAL AT ONCE (operator, 2026-11-11). Uploaded one after another;
      // one that fails does not stop the rest (src/utils/multiUpload).
      const result = await DocumentPicker.getDocumentAsync({
        type: 'application/pdf',
        copyToCacheDirectory: true,
        multiple: true,
      });
      if (result.canceled) return;
      const files = (result.assets || []).filter(Boolean);
      if (!files.length) {
        toast.error('Upload Error', 'No file was selected');
        return;
      }
      setUploading(true);
      if (files.length === 1) {
        toast.info('Uploading', `Uploading ${files[0].name || 'file.pdf'}...`);
      } else {
        toast.info(tUp('uploadingTitle'), tUp('uploadingMany').replace('{n}', String(files.length)));
      }
      // A file that is stored but cannot be read is not "uploaded successfully".
      const unreadable = [];
      // The server is told what is coming, so the bar counts from here and nothing is read before all files are in.
      const sending = createSending(seesDrawings ? files : [], (body) => planToolsAPI.setRunSending(projectId, body),
        { readAfter, idOf: (f) => sameIdFor(projectId, f) });
      const shown = showSending(projectId, files);
      const alive = setInterval(sending.alive, 20000);
      let res;
      try {
        await sending.begin();
        setRun.again();
        res = await uploadEach(files, async (file) => {
          try {
            const got = await dropboxAPI.uploadFile(projectId, await formDataFor(file), file, (bytes, again) => { shown.sent(file, bytes, again); sending.sent(file, bytes); });
            shown.there(file);
            fetchFiles({ quiet: true });                     // in the list as soon as it is there, not after the last one
            if (got?.read?.state === 'failed') unreadable.push({ name: got.name || file.name, ...got.read });
          } catch (error) {
            shown.lost(file);
            await sending.failed(file);
            throw error;
          }
        }, whenLeaving);
      } finally {
        clearInterval(alive);
        shown.end();
        setRun.again();
      }
      if (files.length === 1) {
        if (res.failed.length) {
          const error = res.failed[0].error;
          console.error('Upload failed:', error);
          toast.error('Upload Error', errorDetail(error, 'Could not upload file'));
        } else if (unreadable.length) {
          toast.error(unreadable[0].label, `${unreadable[0].name}: ${unreadable[0].next_step}`);
        } else {
          toast.success('Uploaded', `${files[0].name || 'file.pdf'} uploaded successfully`);
        }
      } else {
        res.failed.forEach((f) => console.error('Upload failed:', f.item?.name, f.error));
        const sum = batchSummary(tUp, res, (f) => f?.name);
        toast[sum.kind](sum.title, sum.body);
        unreadable.forEach((u) => toast.error(u.label, `${u.name}: ${u.next_step}`));
      }
      if (res.ok.length) fetchFiles(); // refresh the file list
    } catch (error) {
      // Surface the real reason so the user sees more than "Could not upload file".
      console.error('Upload failed:', error);
      toast.error('Upload Error', errorDetail(error, 'Could not upload file'));
    } finally {
      setUploading(false);
    }
  };

  const handleViewFile = async (file) => {
    const ext = extOf(file.name);
    if (ext === 'pdf') {
      // Prefer the copy already on disk. PDFViewer prefers `directUrl`, so
      // pointing that at the cached uri is the whole integration — and iOS'
      // WKWebView renders a local file:// through PDFKit with no network.
      const local = await ensureCachedDocFile({
        fileId: file?.id || file?._id,
        cacheVersion: file?.cache_version ?? 0,
        remoteUrl: file?.r2_url || file?.directUrl,
        expectedSize: file?.size,
      });

      // THE BYTES ON DISK WIN, ON EVERY PLATFORM. This used to read
      // `(Platform.OS === 'ios' || offline)`, and `offline` is
      // `fetchState === 'offline'` — a record of how the LAST list fetch went,
      // not a live network signal. The realistic sequence is: load the screen
      // on the street (fetchState 'ok'), Save for offline, walk down into the
      // cellar, tap a plan. `offline` is still 'ok', so Android skipped the
      // correct bytes sitting on this phone and reached for a remote URL that
      // could not resolve. PDFViewer stages a local pdf.js copy for `file://`
      // sources, so Android renders the cached copy fine; there is no reason
      // to consult the network when the file is already here.
      //
      // AND NOTHING IS GIVEN UP BY PREFERRING IT: Android no longer has a
      // remote viewer at all. PDFViewer renders every document from the
      // pdf.js copy staged on the device, and pulls the bytes to disk itself
      // if this has not — so handing it the cached uri only saves a round
      // trip it would otherwise make.
      if (local) {
        setSelectedPdfFile({ ...file, directUrl: local });
        setPdfViewerVisible(true);
        return;
      }

      if (offline) {
        toast.info(
          'Not saved on this device',
          'No saved copy of this plan is on this device yet. Reconnect to load it.',
        );
        return;
      }

      // If file has r2_url, pass it directly instead of calling getFileUrl
      setSelectedPdfFile(file.r2_url ? { ...file, directUrl: file.r2_url } : file);
      setPdfViewerVisible(true);
      return;
    }

    // ⚠️ NON-PDF LIMIT: .docx/.xlsx are handed to another app via a REMOTE url.
    // There is no offline path for them, so don't let the tap just fail.
    if (offline) {
      toast.info(
        'Not available offline',
        `${(ext || 'This file type').toUpperCase()} files open in another app over the network. Reconnect to open ${file.name}.`,
      );
      return;
    }

    try {
      const { url } = await dropboxAPI.getFileUrl(projectId, file.path);
      if (url) {
        await Linking.openURL(url);
      } else {
        toast.error('Error', 'Could not get file URL');
      }
    } catch (error) {
      console.error('Failed to get file URL:', error);
      toast.error('Error', error.response?.data?.detail || 'Could not open file');
    }
  };

  // ── DOWNLOAD NEVER PUTS A TOKEN IN A URL ───────────────────────────────
  //
  // This used to build `/content?token=` from window.localStorage. A phone
  // has no window.localStorage, so the token was empty and the browser opened
  // on {"detail":"Not authenticated"}; on the web it worked by putting the
  // 30-day session token in the address bar. See fileDownloadPlan.js.
  const handleDownloadFile = async (file) => {
    if (Platform.OS === 'web') {
      if (offline) {
        toast.info(tDl('offlineTitle'), tDl('offlineBody'));
        return;
      }
      try {
        const source = downloadSource(file);
        if (source === 'stored') {
          // A 15-minute link signed for this account, opened in a new tab.
          await openSignedDownload(file.id || file._id, { attachment: true });
        } else if (source === 'dropbox') {
          // Dropbox's own short-lived link; it never carried our token.
          const res = await dropboxAPI.getFileUrl(projectId, file.path);
          if (!res?.url) throw Object.assign(new Error('notStored'), { code: 'notStored' });
          await Linking.openURL(res.url);
        } else {
          toast.error(tDl('failTitle'), tDl('notStored'));
        }
      } catch (error) {
        toast.error(tDl('failTitle'), tDl(error?.code || signedUrlErrorKey(error)));
      }
      return;
    }

    // NATIVE: bytes to the device with the token in a HEADER. Android then
    // saves them straight into Downloads (saveToDownloads.js); iPhone keeps
    // the share sheet, whose "Save to Files" is the save. A plan already saved
    // for offline is taken from disk, so this is not refused offline up front.
    if (download) return;
    const job = startNativeDownload({
      file,
      projectId,
      onProgress: (written, expected) =>
        setDownload((d) => (d ? { ...d, written, expected } : d)),
    });
    setDownload({
      name: file.name, written: 0, expected: Number(file?.size) || null, cancel: job.cancel,
    });
    try {
      const { uri } = await job.promise;
      setDownload(null);
      if (Platform.OS === 'android') {
        try {
          const res = await saveToAndroidDownloads(uri, file, { confirmFirstPick: askWhereToSave });
          if (res.saved) {
            toast.success(
              tDl('savedTitle'),
              tDl('savedBody').replace('{name}', res.name).replace('{folder}', res.folder || 'Download'),
            );
          } else {
            toast.info(tDl('notSavedTitle'), tDl('noFolder'));
          }
          return;
        } catch (_e) {
          // The file is on the device; never strand it. The share sheet is
          // the way out when the folder could not be written.
          toast.error(tDl('failTitle'), tDl('saveFailed'));
        }
      }
      if (!(await shareDownloadedFile(uri, file))) {
        toast.info(tDl('failTitle'), tDl('shareUnavailable'));
      }
    } catch (error) {
      setDownload(null);
      const code = error?.code || 'failBody';
      if (code === 'cancelled') toast.info(tDl('downloading'), tDl('cancelled'));
      else if (code === 'network' && offline) toast.info(tDl('offlineTitle'), tDl('offlineBody'));
      else toast.error(tDl('failTitle'), tDl(code));
    }
  };

  // Android asks for the folder once; say why before the system picker opens.
  const askWhereToSave = () => new Promise((resolve) => {
    Alert.alert(tDl('pickTitle'), tDl('pickBody'), [
      { text: tDl('cancel'), style: 'cancel', onPress: () => resolve(false) },
      { text: tDl('pickGo'), onPress: () => resolve(true) },
    ], { cancelable: true, onDismiss: () => resolve(false) });
  });

  const downloadMeta = () => {
    if (!download) return '';
    const frac = downloadFraction(download.written, download.expected);
    if (frac === null) {
      return tDl('progressUnknown').replace('{done}', String(megabytes(download.written)));
    }
    return tDl('progress')
      .replace('{pct}', String(Math.round(frac * 100)))
      .replace('{total}', String(megabytes(download.expected)));
  };
  const downloadPct = download
    ? downloadFraction(download.written, download.expected)
    : null;

  // Opens the themed confirmation modal. Actual delete happens in confirmDeleteFile().
  const handleDeleteFile = (file) => {
    const canDelete = isAdmin;
    if (!canDelete) {
      toast.error('Not allowed', 'Only company owners or admins can delete files.');
      return;
    }
    setFileToDelete(file);
  };

  const confirmDeleteFile = async () => {
    if (!fileToDelete || deleting) return;
    const file = fileToDelete;
    setDeleting(true);
    try {
      await dropboxAPI.deleteFile(projectId, file.id);
      toast.success('Deleted', `${file.name} permanently deleted`);
      setFileToDelete(null);
      fetchFiles();
    } catch (error) {
      console.error('Delete failed:', error);
      toast.error('Delete Error', error.response?.data?.detail || 'Could not delete file');
    } finally {
      setDeleting(false);
    }
  };

  // Filter files
  // Recomputed whenever the list or the disk changes. Cheap: a set membership
  // test per file over a Set built by one directory read.
  const readiness = readinessOf({
    files, cachedNames, nameOf: nameOfFile, sync: project?.dropbox_sync,
  });

  const filteredFiles = files.filter((file) => {
    // Search filter
    if (searchQuery && !file.name?.toLowerCase().includes(searchQuery.toLowerCase())) {
      return false;
    }

    // Type filter
    if (filterType !== 'all') {
      const ext = file.name?.split('.').pop()?.toLowerCase();
      if (filterType === 'pdf' && ext !== 'pdf') return false;
      if (filterType === 'image' && !['png', 'jpg', 'jpeg', 'gif'].includes(ext)) return false;
      if (filterType === 'document' && !['doc', 'docx', 'xls', 'xlsx'].includes(ext)) return false;
    }

    return true;
  });

  // BOTH NUMBERS FROM THIS LIST. `POST /sync-dropbox` also returns a
  // file_count, taken from a recursive Dropbox listing while the copy into
  // project_files is still running -- correct about Dropbox, wrong about the
  // tree below. Borrowing it for half the sentence would make "412 files in 9
  // folders" true of neither. It climbs as rows arrive, which is what it means.
  const fileGroups = groupByFolder(filteredFiles);
  const collisions = collidingNames(files);
  const headline = treeHeadline(filteredFiles, lastSynced);

  const filterOptions = [
    { key: 'all', label: 'All Files' },
    { key: 'pdf', label: 'PDFs' },
    { key: 'image', label: 'Images' },
    { key: 'document', label: 'Documents' },
  ];

  return (
    <AnimatedBackground>
      <SafeAreaView style={s.container} edges={['top']}>
        {/* Header */}
        <View style={s.header}>
          <View style={s.headerLeft}>
            <GlassButton
              variant="icon"
              icon={<ArrowLeft size={20} strokeWidth={1.5} color={colors.text.primary} />}
              onPress={() => backOr(router, `/project/${projectId}`)}
            />
            <HeaderBrand />
          </View>
        </View>

        <ScrollView
          style={s.scrollView}
          contentContainerStyle={s.scrollContent}
          showsVerticalScrollIndicator={false}
        >
          {/* Title row: name, count, and the three everyday actions. */}
          <View style={s.titleSection}>
            <View style={s.titleRow}>
              <View style={s.titleCol}>
                <View style={s.titleLine}>
                  <Text style={s.titleText}>Files</Text>
                  {!loading && files.length > 0 && (
                    <Text style={s.titleCount}>{files.length}</Text>
                  )}
                </View>
                <Text style={s.titleLabel} numberOfLines={1}>{project?.name || 'PROJECT'}</Text>
              </View>
              {!loading && (
                <View style={s.titleActions}>
                  {isAdmin && (
                    <SoftPebble
                      onPress={handleUploadFile}
                      disabled={uploading}
                      accessibilityRole="button"
                      accessibilityLabel="Upload PDF"
                    >
                      {uploading
                        ? <ActivityIndicator size="small" color={colors.primary} />
                        : <Upload size={19} strokeWidth={1.7} color={colors.primary} />}
                    </SoftPebble>
                  )}
                  {isAdmin && (project?.dropbox_folder_path ? (
                    <SyncIconButton
                      status={syncStatus === 'syncing' ? 'syncing' : syncStatus === 'success' ? 'success' : syncStatus === 'error' ? 'error' : 'idle'}
                      onPress={handleSync}
                      disabled={syncing}
                      accessibilityLabel="Sync Dropbox"
                    />
                  ) : (
                    <SoftPebble
                      onPress={openFolderPicker}
                      accessibilityRole="button"
                      accessibilityLabel="Link a Dropbox folder"
                    >
                      <Folder size={19} strokeWidth={1.7} color={colors.text.primary} />
                    </SoftPebble>
                  ))}
                  <SoftPebble
                    onPress={() => setShowSettings(true)}
                    accessibilityRole="button"
                    accessibilityLabel="Folder and site device settings"
                  >
                    <MoreHorizontal size={19} strokeWidth={1.7} color={colors.text.primary} />
                  </SoftPebble>
                </View>
              )}
            </View>
          </View>

          <ScanNotice projectId={projectId} version={files.length} listed={namesSaid(drawings)} />

          {loading ? (
            <View style={s.loadingContainer}>
              <GlassSkeleton width="100%" height={60} style={s.mb12} />
              <GlassSkeleton width="100%" height={80} style={s.mb12} />
              <GlassSkeleton width="100%" height={80} style={s.mb12} />
              <GlassSkeleton width="100%" height={80} />
            </View>
          ) : (
            <>
              {/* A failed load is not an empty project. Disclose which it was,
                  above the list (or the absence of one) it describes. */}
              {fetchState !== 'ok' && (
                <OfflineNotice
                  mode={fetchState}
                  cachedCount={files.length}
                  style={s.mb12}
                />
              )}

              {setRun.live || justEnded(setRun.run) || (here && (here.files || seesDrawings)) ? (
                <ReadingProgress run={setRun.run} job={project?.name} sending={uploading} mayRead={mayRead} mayLeaveOut={mayRead} onChanged={setRun.again} onUpload={isAdmin ? handleUploadFile : null} onOpen={() => router.push(`/projects/${projectId}/plan-tools`)} />
              ) : null}
              {mayRead && isAdmin ? (
                <View style={s.readAfterRow}>
                  {readWords.known ? (
                    <Switch
                      value={readAfter}
                      onValueChange={setReadChoice}
                      disabled={uploading || readsAlready}
                      trackColor={{ false: colors.glass.border, true: colors.switchOn }}
                      thumbColor={colors.switchThumb}
                      activeThumbColor={colors.switchThumb}
                      accessibilityLabel="Read the drawings when all files are uploaded"
                    />
                  ) : <ActivityIndicator color={colors.primary} />}
                  <View style={s.readAfterText}>
                    <Text style={s.readAfterTitle}>Read the drawings when all files are uploaded</Text>
                    <Text style={s.readAfterHint}>{readWords.hint}</Text>
                  </View>
                </View>
              ) : null}

              {/* File list or empty state — the "No Files" cards render ONLY
                  when the server actually answered with none. */}
              {fetchState !== 'ok' || (files.length === 0 && (uploading || setRun.live)) ? null : files.length === 0 && !project?.dropbox_folder_path ? (
                <GlassCard style={s.notLinkedCard}>
                  <Cloud size={48} strokeWidth={1} color={colors.text.muted} />
                  <Text style={s.notLinkedTitle}>No Files Yet</Text>
                  <Text style={s.notLinkedDesc}>
                    Upload PDFs directly or choose a Dropbox folder to sync files for this project.
                  </Text>
                </GlassCard>
              ) : files.length === 0 ? (
                <GlassCard style={s.notLinkedCard}>
                  <Cloud size={48} strokeWidth={1} color={colors.text.muted} />
                  <Text style={s.notLinkedTitle}>No Files Found</Text>
                  <Text style={s.notLinkedDesc}>
                    Tap sync to pull files from Dropbox, or upload a PDF directly.
                  </Text>
                </GlassCard>
              ) : null}

              {/* Search and Filter */}
              <View style={s.searchRow}>
                <View style={s.searchContainer}>
                  <GlassInput
                    value={searchQuery}
                    onChangeText={setSearchQuery}
                    placeholder="Search files..."
                    leftIcon={<Search size={18} strokeWidth={1.5} color={colors.text.subtle} />}
                  />
                </View>
              </View>

              {/* WHETHER THIS DEVICE CAN BE TAKEN AT ITS WORD, above the
                  list rather than after it. He decides whether to walk into a
                  basement while standing here; the answer has to be on the way
                  in, not at the bottom of a scroll. Renders nothing at all
                  when the set is complete and current — a banner that is
                  always there is furniture. */}
              {/* "May be out of date" is a claim that this device could not pick up
                  newer records. Right after the server has just answered this
                  screen's own request, that claim is false, and there is nothing
                  for the user to do about it. Show it only when the server could
                  not be reached. The other states (never ready, no space,
                  still saving) are unaffected. */}
              {/* Only what the small "saved on this device" line below cannot
                  say: full and stopped, or out of date with no server reply.
                  A phone never set up to hold this project offline is not a
                  tablet that failed (src/utils/siteDeviceReadiness
                  .readinessForFilesScreen). */}
              <SiteReadinessNotice readiness={readinessForFilesScreen(held.readiness, fetchState)} />

              {/* Filter Tabs */}
              <ScrollView
                horizontal
                showsHorizontalScrollIndicator={false}
                style={s.filterScroll}
                contentContainerStyle={s.filterContainer}
              >
                {filterOptions.map((option) => (
                  // soft pills; the chosen filter stays dented
                  <GlassButton
                    key={option.key}
                    title={option.label}
                    selected={filterType === option.key}
                    onPress={() => setFilterType(option.key)}
                    style={s.filterPill}
                    textStyle={s.filterPillText}
                  />
                ))}
              </ScrollView>

              {/* ── OFFLINE READINESS ────────────────────────────────────
                  The sentence the CP acts on before he goes underground.
                  Computed from the DISK on every render, never from a stored
                  flag: a flag goes stale the moment a drawing changes in
                  Dropbox and bumps its cache_version, and it would then promise
                  something untrue at the exact moment it matters. */}
              {readiness.state === READY_UNCHECKED ? (
                <SoftBox kind="slimw" style={s.readyStripSlot} contentStyle={s.readyStrip}>
                  <Text style={s.readyTextMuted}>
                    {readiness.neverSynced
                      ? 'Not checked yet — sync this project to see which plans are saved on this device.'
                      : 'Not checked yet — the last sync did not finish, so what is saved here cannot be confirmed.'}
                  </Text>
                </SoftBox>
              ) : readiness.state === READY_ALL ? (
                <SoftBox kind="slimw" style={s.readyStripSlot} contentStyle={s.readyStrip}>
                  <Check size={16} strokeWidth={2} color={semantic.verified} />
                  <Text style={s.readyTextOk}>
                    All {readiness.savable} plan{readiness.savable === 1 ? '' : 's'} saved on this device
                  </Text>
                </SoftBox>
              ) : (
                <SoftBox kind="slimw" style={s.readyStripSlot} contentStyle={s.readyStrip}>
                  <View style={{ flex: 1 }}>
                    <Text style={s.readyText}>
                      {readiness.state === READY_NONE
                        ? `No plans saved on this device · ${megabytes(readiness.bytesRemaining)} MB`
                        : `${readiness.saved} of ${readiness.savable} saved · ${megabytes(readiness.bytesRemaining)} MB to go`}
                    </Text>
                  </View>
                  <GlassButton
                    title={savingAll
                      ? `Saving ${saveProgress.done} of ${saveProgress.total}...`
                      : 'Save for offline'}
                    onPress={handleSaveAll}
                    disabled={savingAll || offline}
                    textStyle={s.saveAllText}
                  />
                </SoftBox>
              )}

              {/* OUT OF THE DENOMINATOR, WITH THE REASON. These files failed
                  their R2 upload during the sync, so there are no bytes to
                  fetch and retrying cannot help. Counting them would mean the
                  CP can never reach a clean state, and a number that can never
                  be satisfied is one he learns to ignore. */}
              {readiness.unsavable > 0 && (
                <Text style={s.readyUnsavable}>
                  {readiness.unsavable} plan{readiness.unsavable === 1 ? '' : 's'} cannot be saved —
                  {readiness.unsavable === 1 ? ' it did' : ' they did'} not finish syncing from Dropbox.
                  Sync again to try to repair {readiness.unsavable === 1 ? 'it' : 'them'}.
                </Text>
              )}

              {/* NEVER A BARE COUNT UNDER AN AMBIGUOUS LABEL. The sentence
                  names both quantities and says what the timestamp refers to;
                  both numbers are derived from the list rendered below it. */}
              <Text style={s.filesCount}>{headline}</Text>

              {/* Files List */}
              <View style={s.filesList}>
                {filteredFiles.length > 0 ? (
                  fileGroups.map(([folderPath, groupFiles]) => (
                  <View key={folderPath} style={s.folderGroup}>
                    <View style={s.folderGroupHeader}>
                      <Folder size={14} strokeWidth={1.5} color={isDark ? DROPBOX_BLUE_ON_DARK : DROPBOX_BLUE} />
                      <Text style={s.folderGroupName} numberOfLines={1}>
                        {folderLabel(folderPath)}
                      </Text>
                      <Text style={s.folderGroupCount}>
                        {groupFiles.length} file{groupFiles.length === 1 ? '' : 's'}
                      </Text>
                    </View>
                    {folderPath !== UNFILED && folderLabel(folderPath) !== folderPath && (
                      <Text style={s.folderGroupPath} numberOfLines={1}>{folderPath}</Text>
                    )}
                  {groupFiles.map((file, index) => {
                    const typeInfo = getFileTypeInfo(file.name || '');
                    const FileIcon = typeInfo.icon;

                    return (
                      <SoftBox
                        key={file.path || index}
                        kind="card"
                        style={s.fileItemSlot}
                        contentStyle={s.fileItem}
                        onPress={() => handleViewFile(file)}
                        onLongPress={isAdmin ? () => handleDeleteFile(file) : undefined}
                        delayLongPress={500}
                      >
                        {/* File Icon — or page one of the plan, when we have
                            it. Only PDFs have pages; everything else keeps the
                            icon it always had. */}
                        <PlanThumb
                          projectId={projectId}
                          fileId={typeInfo.label === 'PDF' ? (file.id || file._id) : null}
                          cacheVersion={file.cache_version ?? 0}
                          style={s.fileThumb}
                          fallback={(
                            <View
                              style={[
                                s.fileIconContainer,
                                { backgroundColor: `${typeInfo.color}15` },
                              ]}
                            >
                              <FileIcon size={22} strokeWidth={1.5} color={typeInfo.color} />
                              <Text style={[s.fileTypeLabel, { color: typeInfo.color }]}>
                                {typeInfo.label}
                              </Text>
                            </View>
                          )}
                        />

                        {/* File Info */}
                        <View style={s.fileInfo}>
                          <Text style={s.fileName} numberOfLines={1}>
                            {file.name}
                          </Text>
                          <View style={s.fileMeta}>
                            <Text style={s.fileMetaText}>
                              {formatFileSize(file.size)}
                            </Text>
                            {/* NAMED HERE, NOT DISCOVERED IN A CELLAR. Only
                                rows the device has GIVEN UP on — a sheet still
                                queued is arriving, not missing, and marking it
                                would teach him to read past the marker on the
                                one that matters. */}
                            {held.absent && held.absent.has(String(file.id || file._id)) && (
                              <>
                                <Text style={s.fileMetaDot}>•</Text>
                                <Text style={s.fileAbsent}>Not on this device</Text>
                              </>
                            )}
                            {file.modified && (
                              <>
                                <Text style={s.fileMetaDot}>•</Text>
                                <Text style={s.fileMetaText}>
                                  {new Date(file.modified).toLocaleDateString()}
                                </Text>
                              </>
                            )}
                          </View>
                          {/* Saved before each file had its own stored copy. */}
                          {isColliding(file, collisions) && (
                            <Text style={s.collisionNote}>{COLLISION_NOTE}</Text>
                          )}
                          {file.listed_twice && (
                            <Text style={s.collisionNote}>{LISTED_TWICE_NOTE}</Text>
                          )}
                          {file.gone_from_dropbox && (
                            <Text style={s.collisionNote}>{GONE_FROM_DROPBOX_NOTE}</Text>
                          )}
                          {/* WHY THIS PDF HAS NO PLAN INDEX. A whole-project
                              re-issue whose pages mostly carry no sheet number
                              is not sent to the drawing model: its sheets are
                              already indexed from the discipline sets. Said
                              here so a missing index reads as a decision. */}
                          {/* The company's daily drawing-page limit: the file
                              is saved and is read after midnight. */}
                          {file.index_status?.state === 'waiting_daily_limit' && (
                            <Text style={s.indexSkippedNote}>
                              <Text style={s.indexSkippedLabel}>Saved — reading waits. </Text>
                              {file.index_status.reason}
                            </Text>
                          )}
                          {file.index_status?.state === 'skipped_combined_set' && (
                            <Text style={s.indexSkippedNote} numberOfLines={3}>
                              <Text style={s.indexSkippedLabel}>Combined set — skipped. </Text>
                              {file.index_status.reason
                                || 'Its sheets are already indexed from the discipline sets.'}
                            </Text>
                          )}
                        </View>

                        {/* Actions: the same soft round buttons as everywhere else */}
                        <View style={s.fileActions}>
                          <SoftPebble
                            onPress={(e) => {
                              if (e && e.stopPropagation) e.stopPropagation();
                              handleViewFile(file);
                            }}
                            accessibilityRole="button"
                            accessibilityLabel="View"
                          >
                            <Eye size={19} strokeWidth={1.6} color={colors.text.primary} />
                          </SoftPebble>
                          <View style={s.fileActionCol}>
                            <SoftPebble
                              onPress={(e) => {
                                if (e && e.stopPropagation) e.stopPropagation();
                                handleDownloadFile(file);
                              }}
                              accessibilityRole="button"
                              accessibilityLabel={Platform.OS === 'ios' ? tDl('saveLabel') : tDl('downloadLabel')}
                            >
                              <Download size={19} strokeWidth={1.6} color={colors.text.primary} />
                            </SoftPebble>
                            {Platform.OS === 'ios' && (
                              <Text style={s.fileActionLabel}>{tDl('saveLabel')}</Text>
                            )}
                          </View>
                        </View>
                        {/* "Read, 42 pages", or why it could not be: the whole width of the card. */}
                        <DrawingFileState file={drawingOf.get(String(file.id || file._id))} />
                      </SoftBox>
                    );
                  })}
                  </View>
                  ))
                ) : (searchQuery || filterType !== 'all' || fetchState === 'ok') ? (
                  <View style={s.emptyFiles}>
                    <FolderOpen size={48} strokeWidth={1} color={colors.text.subtle} />
                    <Text style={s.emptyText}>
                      {searchQuery || filterType !== 'all'
                        ? 'No files match your search'
                        : 'No files in this folder'}
                    </Text>
                    {/* Syncing needs the network — don't offer it when the last
                        load already told us there isn't any. */}
                    {fetchState === 'ok' && (
                      <GlassButton
                        title="Sync from Dropbox"
                        icon={<RefreshCw size={16} strokeWidth={1.5} color={colors.text.primary} />}
                        onPress={handleSync}
                        loading={syncing}
                      />
                    )}
                  </View>
                ) : null}
              </View>
            </>
          )}
        </ScrollView>

        <PDFViewer
          visible={pdfViewerVisible}
          file={selectedPdfFile}
          projectId={projectId}
          onClose={() => { setPdfViewerVisible(false); setSelectedPdfFile(null); }}
        />

        {/* NATIVE DOWNLOAD — progress and a way out. The backdrop does not
            dismiss it: closing the sheet must not leave a transfer running
            that nobody can see. Cancel (or the back button) stops it. */}
        <Modal
          visible={!!download}
          transparent
          animationType="fade"
          onRequestClose={() => download?.cancel?.()}
        >
          <View style={s.modalOverlay}>
            <View style={s.modalBackdrop} />
            <GlassCard style={s.pickerCard}>
              <Text style={s.pickerTitle}>{tDl('downloading')}</Text>
              <Text style={s.dlName} numberOfLines={1}>{download?.name || ''}</Text>
              <View style={s.dlTrack}>
                {downloadPct === null ? (
                  <ActivityIndicator size="small" color={colors.primary} />
                ) : (
                  <View style={[s.dlFill, { width: `${Math.round(downloadPct * 100)}%` }]} />
                )}
              </View>
              <Text style={s.dlMeta}>{downloadMeta()}</Text>
              <GlassButton
                title={tDl('cancel')}
                onPress={() => download?.cancel?.()}
                accessibilityLabel={tDl('cancel')}
              />
            </GlassCard>
          </View>
        </Modal>

        {/* ── PROJECT FILES SETTINGS ────────────────────────────────────
            The Dropbox link, its unlink, and which folders site devices see.
            Set once and rarely touched, so they live behind the ... button
            instead of taking the top of the page above the plans. */}
        <Modal
          visible={showSettings}
          transparent
          animationType="slide"
          onRequestClose={() => setShowSettings(false)}
        >
          <View style={s.sheetOverlay}>
            <Pressable style={s.modalBackdrop} onPress={() => setShowSettings(false)} />
            <View style={[s.sheet, { backgroundColor: isDark ? '#243749' : '#FFFFFF' }]}>
              <View style={s.sheetGrab} />
              <View style={s.pickerHeader}>
                <Text style={s.pickerTitle}>Project files settings</Text>
                <Pressable
                  onPress={() => setShowSettings(false)}
                  accessibilityRole="button"
                  accessibilityLabel="Close"
                  hitSlop={8}
                >
                  <X size={20} strokeWidth={1.5} color={colors.text.muted} />
                </Pressable>
              </View>
              <ScrollView showsVerticalScrollIndicator={false}>
              {/* ── LINKED FOLDER ────────────────────────────────────────
                  One row, one field. Linked-ness is bool(dropbox_folder_path),
                  so there is nothing here to fall out of step with the server. */}
              <GlassCard style={s.linkCard}>
                <Text style={s.cardLabel}>DROPBOX FOLDER</Text>
                {linkedFolder ? (
                  <>
                    <Pressable
                      onPress={isAdmin ? () => afterClosingSettings(openFolderPicker) : undefined}
                      disabled={!isAdmin}
                      style={({ pressed }) => [
                        s.linkedRow, pressed && isAdmin && { opacity: 0.7 },
                      ]}
                    >
                      <FolderOpen size={20} strokeWidth={1.5} color={isDark ? DROPBOX_BLUE_ON_DARK : DROPBOX_BLUE} />
                      <Text style={s.linkedPath} numberOfLines={2}>{linkedFolder}</Text>
                      {isAdmin && (
                        <ChevronRight size={18} strokeWidth={1.5} color={colors.text.muted} />
                      )}
                    </Pressable>
                    {isAdmin && (
                      <Pressable
                        onPress={() => afterClosingSettings(() => setConfirmUnlink(true))}
                        accessibilityRole="button"
                        style={({ pressed }) => [s.unlinkBtn, pressed && { opacity: 0.7 }]}
                      >
                        <Unlink size={16} strokeWidth={1.5} color={semantic.neutral} />
                        <Text style={s.unlinkText}>Unlink this folder</Text>
                      </Pressable>
                    )}
                  </>
                ) : (
                  <View style={s.notLinkedRow}>
                    <Text style={s.notLinkedInline}>Not linked</Text>
                    {isAdmin && (
                      <GlassButton
                        title="Choose a folder"
                        icon={<Folder size={16} strokeWidth={1.5} color={colors.text.primary} />}
                        onPress={() => afterClosingSettings(openFolderPicker)}
                      />
                    )}
                  </View>
                )}
              </GlassCard>

              {/* Site-device visibility. Lives beside the folder it scopes. */}
              {/* NOT gated on linkedFolder. A project whose files all arrived
                  through the app has no Dropbox folder, and the server now
                  offers those files a folder to be ticked by — gating the card
                  on a Dropbox link left that the one project where nothing
                  could ever be made visible. The card renders whenever the
                  server offers something selectable. */}
              {isAdmin && (
                <SiteVisibilityPanel projectId={projectId} toast={toast} />
              )}

              </ScrollView>
            </View>
          </View>
        </Modal>

        {/* ── FOLDER PICKER ─────────────────────────────────────────────
            PICKER ONLY, NO TYPED PATH. Nobody types a Dropbox path, and the
            one who tries types it wrong -- the old free-text field on
            project/[id].jsx accepted anything and reported the server's
            rejection as the user's fault. */}
        <Modal
          visible={showFolderPicker}
          transparent
          animationType="fade"
          onRequestClose={() => setShowFolderPicker(false)}
        >
          <View style={s.modalOverlay}>
            <Pressable style={s.modalBackdrop} onPress={() => setShowFolderPicker(false)} />
            <GlassCard style={s.pickerCard}>
              <View style={s.pickerHeader}>
                <Text style={s.pickerTitle}>Choose a Dropbox folder</Text>
                <Pressable onPress={() => setShowFolderPicker(false)} accessibilityRole="button">
                  <X size={20} strokeWidth={1.5} color={colors.text.muted} />
                </Pressable>
              </View>

              <View style={s.currentPathRow}>
                {!!currentPath && (
                  <Pressable
                    onPress={() => fetchFolders(currentPath.split('/').slice(0, -1).join('/'))}
                    style={s.backBtn}
                  >
                    <ChevronLeft size={18} strokeWidth={1.5} color={colors.text.muted} />
                    <Text style={s.backText}>Back</Text>
                  </Pressable>
                )}
                <Text style={s.currentPathText} numberOfLines={1}>
                  {currentPath || '/ (Root)'}
                </Text>
              </View>

              {/* ROOT IS NOT A PROJECT FOLDER, and the reason is on screen.
                  At depth 0 currentPath is '', which the server reads as "link
                  to the root of the Dropbox scope". The sync lists RECURSIVELY,
                  so a root link copies every file the company owns into this
                  one project. There is no control here to press -- the branch
                  states why instead of rendering a disabled button with no
                  explanation. */}
              {currentPath ? (
                <Pressable
                  onPress={() => handleSelectFolder(currentPath)}
                  disabled={linking}
                  style={({ pressed }) => [
                    s.selectCurrentBtn,
                    pressed && { opacity: 0.7 },
                    linking && { opacity: 0.5 },
                  ]}
                >
                  <CheckCircle size={18} strokeWidth={1.5} color={semantic.verified} />
                  <Text style={s.selectCurrentText}>
                    {linking ? 'Linking…' : 'Link this folder'}
                  </Text>
                </Pressable>
              ) : (
                <View style={s.selectRootBlocked}>
                  <Text style={s.selectRootBlockedText}>
                    Open a folder to link it. A project cannot be linked to all of
                    Dropbox — every file your company stores would be copied into
                    this project.
                  </Text>
                </View>
              )}

              <ScrollView style={s.pickerList}>
                {loadingFolders ? (
                  <ActivityIndicator size="small" color={colors.text.primary} style={s.mb12} />
                ) : folders.length > 0 ? (
                  folders.map((folder, index) => (
                    <Pressable
                      key={folder.path || index}
                      onPress={() => fetchFolders(folder.path)}
                      style={({ pressed }) => [s.folderItem, pressed && { opacity: 0.7 }]}
                    >
                      <Folder size={18} strokeWidth={1.5} color={isDark ? DROPBOX_BLUE_ON_DARK : DROPBOX_BLUE} />
                      <Text style={s.folderName} numberOfLines={1}>{folder.name}</Text>
                      <ChevronRight size={16} strokeWidth={1.5} color={colors.text.subtle} />
                    </Pressable>
                  ))
                ) : (
                  <Text style={s.noFolders}>No subfolders here</Text>
                )}
              </ScrollView>
            </GlassCard>
          </View>
        </Modal>

        {/* SAYS WHAT IT DOES AND WHAT IT DOES NOT DELETE. Unlinking clears one
            field; it does not touch Dropbox, and it does not remove the files
            already copied into this project. Someone who believes it deletes
            their drawings will not press it, and someone who believes it
            cleans up will be surprised later. */}
        <ConfirmDialog
          visible={confirmUnlink}
          title="Unlink this Dropbox folder?"
          message={
            linkedFolder
              ? `This project will stop reading from ${linkedFolder}.`
              : 'This project will stop reading from Dropbox.'
          }
          details={[
            'Nothing in your Dropbox is changed or deleted',
            'Files already synced into this project stay, and stay openable',
            'New or changed files in Dropbox will no longer arrive here',
            'You can link the same folder again at any time',
          ]}
          confirmLabel={unlinking ? 'Unlinking…' : 'Unlink folder'}
          cancelLabel="Keep it linked"
          destructive
          onConfirm={handleUnlink}
          onCancel={() => { if (!unlinking) setConfirmUnlink(false); }}
        />

        <ConfirmDialog
          visible={!!fileToDelete}
          title="Delete this file?"
          message={fileToDelete ? `You are about to permanently delete "${fileToDelete.name}".` : ''}
          details={[
            'Removes the file from Cloudflare R2 storage',
            'Removes the database record and any annotations',
            'This action cannot be undone',
          ]}
          confirmLabel={deleting ? 'Deleting…' : 'Delete permanently'}
          cancelLabel="Cancel"
          destructive
          onConfirm={confirmDeleteFile}
          onCancel={() => { if (!deleting) setFileToDelete(null); }}
        />
      </SafeAreaView>
    </AnimatedBackground>
  );
}

function buildStyles(colors, isDark) {
  return StyleSheet.create({
  container: {
    flex: 1,
  },
  linkCard: {
    marginBottom: spacing.md,
    padding: spacing.lg,
  },
  cardLabel: {
    ...typography.label,
    color: colors.text.muted,
    marginBottom: spacing.md,
  },
  linkedRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
  },
  linkedPath: {
    flex: 1,
    fontSize: 15,
    color: colors.text.primary,
  },
  unlinkBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
    marginTop: spacing.md,
    paddingVertical: spacing.sm,
  },
  unlinkText: {
    fontSize: 14,
    fontWeight: '600',
    color: semantic.neutral,
  },
  notLinkedRow: {
    gap: spacing.md,
  },
  notLinkedInline: {
    fontSize: 15,
    color: colors.text.muted,
  },
  siteHint: {
    fontSize: 13,
    lineHeight: 18,
    color: colors.text.muted,
    marginBottom: spacing.md,
  },
  siteRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    paddingVertical: spacing.sm,
  },
  siteName: {
    flex: 1,
    fontSize: 14,
    color: colors.text.primary,
  },
  folderGroup: {
    marginBottom: spacing.lg,
    // The cards sit inside the group, not directly in filesList, so the list's
    // own gap never reached them and they touched. Space them here.
    gap: spacing.sm,
  },
  folderGroupHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
    paddingVertical: spacing.sm,
  },
  folderGroupName: {
    flex: 1,
    ...typography.label,
    color: colors.text.secondary,
  },
  folderGroupCount: {
    fontSize: 12,
    color: colors.text.subtle,
  },
  folderGroupPath: {
    fontSize: 11,
    color: colors.text.subtle,
    marginBottom: spacing.sm,
  },
  collisionNote: {
    fontSize: 12,
    lineHeight: 16,
    color: semantic.neutral,
    marginTop: 4,
  },
  indexSkippedNote: {
    fontSize: 12,
    lineHeight: 16,
    color: semantic.neutral,
    marginTop: 4,
  },
  indexSkippedLabel: {
    fontWeight: '600',
  },
  modalOverlay: {
    flex: 1,
    justifyContent: 'center',
    padding: spacing.lg,
  },
  modalBackdrop: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: 'rgba(0,0,0,0.6)',
  },
  pickerCard: {
    padding: spacing.lg,
    maxHeight: '80%',
  },
  dlName: {
    fontSize: 14,
    color: colors.text.secondary,
    marginTop: spacing.xs,
    marginBottom: spacing.md,
  },
  dlTrack: {
    height: 8,
    borderRadius: 4,
    overflow: 'hidden',
    justifyContent: 'center',
    backgroundColor: withAlpha(colors.text.primary, 0.12),
  },
  dlFill: {
    height: 8,
    backgroundColor: colors.primary,
  },
  dlMeta: {
    fontSize: 13,
    color: colors.text.muted,
    marginTop: spacing.sm,
    marginBottom: spacing.md,
  },
  pickerHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: spacing.md,
  },
  pickerTitle: {
    fontSize: 18,
    fontWeight: '600',
    color: colors.text.primary,
  },
  currentPathRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    marginBottom: spacing.md,
  },
  backBtn: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  backText: {
    fontSize: 14,
    color: colors.text.muted,
  },
  currentPathText: {
    flex: 1,
    fontSize: 13,
    color: colors.text.muted,
  },
  selectCurrentBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing.sm,
    paddingVertical: 12,
    borderRadius: borderRadius.md,
    backgroundColor: withAlpha('#ffffff', 0.06),
    borderWidth: 1,
    borderColor: withAlpha('#ffffff', 0.12),
    marginBottom: spacing.md,
  },
  selectCurrentText: {
    fontSize: 14,
    fontWeight: '600',
    color: colors.text.primary,
  },
  selectRootBlocked: {
    padding: spacing.md,
    borderRadius: borderRadius.md,
    backgroundColor: withAlpha('#ffffff', 0.04),
    marginBottom: spacing.md,
  },
  selectRootBlockedText: {
    fontSize: 13,
    lineHeight: 18,
    color: colors.text.muted,
  },
  pickerList: {
    maxHeight: 320,
  },
  folderItem: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    paddingVertical: 12,
  },
  folderName: {
    flex: 1,
    fontSize: 15,
    color: colors.text.primary,
  },
  noFolders: {
    fontSize: 14,
    color: colors.text.subtle,
    paddingVertical: spacing.md,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.md,
    borderBottomWidth: 1,
    borderBottomColor: withAlpha('#ffffff', 0.08),
  },
  headerLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
  },
  logoText: {
    ...typography.label,
    color: colors.text.muted,
  },
  scrollView: {
    flex: 1,
  },
  scrollContent: {
    padding: spacing.lg,
    paddingBottom: 120,
  },
  titleSection: {
    marginBottom: spacing.md,
  },
  titleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
  },
  titleCol: {
    flex: 1,
    minWidth: 0,
  },
  titleLine: {
    flexDirection: 'row',
    alignItems: 'baseline',
    gap: spacing.sm,
  },
  titleCount: {
    fontSize: 14,
    color: colors.text.subtle,
  },
  titleActions: {
    flexDirection: 'row',
    gap: spacing.sm,
  },
  iconAction: {
    width: 40,
    height: 40,
    borderRadius: 12,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.glass.background,
    borderWidth: 1,
    borderColor: colors.glass.border,
  },
  iconActionPrimary: {
    backgroundColor: withAlpha(colors.primary, 0.15),
    borderColor: withAlpha(colors.primary, 0.3),
  },
  sheetOverlay: {
    flex: 1,
    justifyContent: 'flex-end',
  },
  sheet: {
    maxHeight: '85%',
    borderTopLeftRadius: 24,
    borderTopRightRadius: 24,
    paddingHorizontal: spacing.md,
    paddingTop: spacing.sm,
    paddingBottom: spacing.lg,
  },
  sheetGrab: {
    width: 36,
    height: 4,
    borderRadius: 2,
    backgroundColor: colors.border.medium,
    alignSelf: 'center',
    marginBottom: spacing.md,
  },
  titleLabel: {
    ...typography.label,
    color: colors.text.muted,
    marginTop: 2,
  },
  titleText: {
    fontSize: 30,
    fontFamily: typography.display, fontWeight: '800',
    color: colors.text.primary,
    letterSpacing: -0.5,
  },
  loadingContainer: {
    paddingVertical: spacing.md,
  },
  mb12: {
    marginBottom: spacing.sm,
  },
  notLinkedCard: {
    alignItems: 'center',
    paddingVertical: spacing.xxl,
    gap: spacing.md,
    // Gap before the search bar below so the empty-state card isn't cramped.
    marginBottom: spacing.lg,
  },
  notLinkedTitle: {
    fontSize: 20,
    fontWeight: '500',
    color: colors.text.primary,
  },
  notLinkedDesc: {
    fontSize: 14,
    color: colors.text.muted,
    textAlign: 'center',
    maxWidth: 280,
  },
  configureBtn: {
    marginTop: spacing.md,
  },
  syncBar: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    backgroundColor: colors.glass.background,
    borderRadius: borderRadius.lg,
    borderWidth: 1,
    borderColor: colors.glass.border,
    padding: spacing.md,
    marginBottom: spacing.md,
  },
  syncInfo: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
  },
  syncIndicator: {
    width: 36,
    height: 36,
    borderRadius: borderRadius.full,
    backgroundColor: 'rgba(0, 97, 255, 0.1)', /* brand: Dropbox - intentional, not a token */
    alignItems: 'center',
    justifyContent: 'center',
  },
  syncIndicatorSyncing: {
    backgroundColor: 'rgba(0, 97, 255, 0.2)', /* brand: Dropbox - intentional, not a token */
  },
  syncIndicatorSuccess: {
    backgroundColor: semantic.verifiedBg,
  },
  syncIndicatorError: {
    backgroundColor: semantic.criticalBg,
  },
  syncLabel: {
    fontSize: 14,
    fontWeight: '500',
    color: colors.text.primary,
  },
  syncTime: {
    fontSize: 12,
    color: colors.text.muted,
  },
  readAfterRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.md, minHeight: 56, marginBottom: spacing.md },
  readAfterText: { flex: 1, minWidth: 0 },
  readAfterTitle: { fontSize: 17, lineHeight: 23, fontWeight: '700', color: colors.text.primary },
  readAfterHint: { fontSize: 16, lineHeight: 22, color: colors.text.secondary },
  searchRow: {
    marginBottom: spacing.md,
  },
  searchContainer: {
    flex: 1,
  },
  filterScroll: {
    marginBottom: spacing.md,
  },
  // room above and below so the soft pills' shadows are not clipped by the scroller
  filterContainer: {
    gap: spacing.lg,
    paddingRight: spacing.lg,
    paddingVertical: spacing.md,
    paddingHorizontal: spacing.xs,
  },
  filterPill: { minWidth: 92 },
  filterPillText: { fontSize: 14 },
  filterTab: {
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm,
    backgroundColor: colors.glass.background,
    borderRadius: borderRadius.full,
    borderWidth: 1,
    borderColor: colors.glass.border,
  },
  filterTabActive: {
    backgroundColor: withAlpha('#ffffff', 0.15),
    borderColor: withAlpha('#ffffff', 0.3),
  },
  filterTabText: {
    fontSize: 13,
    fontWeight: '500',
    color: colors.text.muted,
  },
  filterTabTextActive: {
    color: colors.text.primary,
  },
  filesCount: {
    fontSize: 12,
    color: colors.text.muted,
    marginBottom: spacing.sm,
  },

  // ── Offline readiness strip ────────────────────────────────────────────
  // Sits directly above the list it describes. Full touch target on the
  // action: this is a gloved thumb, outdoors, deciding whether to go down.
  readyStripSlot: { marginBottom: spacing.lg },
  readyStrip: {
    flexDirection: 'row', alignItems: 'center', gap: spacing.sm,
    paddingVertical: spacing.sm, paddingHorizontal: spacing.lg,
    minHeight: 56,
  },
  readyText: { flex: 1, fontSize: 13, fontWeight: '600', color: colors.text.secondary },
  readyTextOk: { flex: 1, fontSize: 13, fontWeight: '600', color: semantic.verified },
  readyTextMuted: { flex: 1, fontSize: 13, color: colors.text.muted, lineHeight: 18 },
  saveAllBtn: {
    minHeight: 44, justifyContent: 'center',
    paddingHorizontal: spacing.md, borderRadius: 999,
    borderWidth: 1, borderColor: withAlpha(colors.primary, 0.3),
    backgroundColor: withAlpha(colors.primary, 0.15),
  },
  saveAllText: { fontSize: 14, fontWeight: '600' },
  readyUnsavable: {
    fontSize: 12, color: colors.text.muted, lineHeight: 17,
    marginBottom: spacing.sm,
  },
  filesList: {
    gap: spacing.sm,
  },
  fileItemSlot: { marginBottom: spacing.lg },
  fileItem: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: spacing.md,
    padding: spacing.md,
  },
  fileItemPressed: {
    backgroundColor: withAlpha('#ffffff', 0.12),
  },
  // The one thing on this row that is a warning rather than a detail, so it
  // is the one thing on it that is not grey.
  fileAbsent: {
    fontSize: 12,
    fontWeight: '600',
    color: semantic.critical,
  },
  fileIconContainer: {
    width: 56,
    height: 56,
    borderRadius: borderRadius.lg,
    alignItems: 'center',
    justifyContent: 'center',
  },
  // Same footprint as the icon it replaces, so a row with a thumbnail and a
  // row without are the same height and the list does not jump as they load.
  // White ground because a plan sheet is white and a transparent JPEG edge
  // against a dark surface reads as a rendering fault.
  // A plan's first page is white paper, so on the light page it needs an edge: a firm outline in the opposite tone to
  // the theme (dark on light, light on dark) so the sheet reads as an object, not a hole.
  fileThumb: {
    width: 56,
    height: 56,
    borderRadius: borderRadius.lg,
    backgroundColor: '#ffffff',
    borderWidth: 1.5,
    borderColor: isDark ? withAlpha('#ECEDE9', 0.65) : withAlpha('#1C2B38', 0.65),
  },
  fileTypeLabel: {
    fontSize: 9,
    fontWeight: '700',
    marginTop: 2,
  },
  fileInfo: {
    flex: 1,
    // On a narrow phone the three action buttons would leave the name a few pixels; below this width they wrap under it.
    minWidth: 110,
  },
  fileName: {
    fontSize: 15,
    fontWeight: '500',
    color: colors.text.primary,
    marginBottom: 4,
  },
  fileMeta: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  fileMetaText: {
    fontSize: 12,
    color: colors.text.muted,
  },
  fileMetaDot: {
    marginHorizontal: spacing.xs,
    color: colors.text.subtle,
  },
  fileActions: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.md,
  },
  fileActionCol: { alignItems: 'center', gap: 2 },
  fileActionBtn: {
    width: 36,
    height: 36,
    borderRadius: borderRadius.md,
    backgroundColor: colors.glass.background,
    alignItems: 'center',
    justifyContent: 'center',
  },
  // iPhone: the download button says "Save" (it opens the share sheet).
  fileActionBtnLabeled: {
    width: 'auto',
    flexDirection: 'row',
    gap: 4,
    paddingHorizontal: spacing.sm,
  },
  fileActionLabel: {
    fontSize: 12,
    color: colors.text.muted,
  },
  emptyFiles: {
    alignItems: 'center',
    paddingVertical: spacing.xxl,
    gap: spacing.md,
  },
  emptyText: {
    fontSize: 15,
    color: colors.text.muted,
    textAlign: 'center',
  },
});
}
