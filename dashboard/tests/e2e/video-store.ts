// The store of the tests of the video screen, made with the real `mcc` and with videos that
// ffmpeg draws here. Nothing of it is in git (INV-1).
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

import { ROOT, type Store } from './store.js';

const MCC = join(ROOT, '.venv/bin/mcc');

export const PROJECT = 'ejemplo-video';
export const OTHER = 'ejemplo-otro';
export const TITLES = {
  versions: 'Si Saturno cayera al mar, flotaría',
  frames30: 'Fotogramas a 30',
  framesNtsc: 'Fotogramas a 30000/1001',
  long: 'Un minuto entero',
  broken: 'Un archivo que no es un vídeo',
  empty: 'Todavía sin montar',
} as const;

/** The blocks of the number of the frame: each 16 px wide, the lowest bit first. */
export const BITS = 12;
export const BLOCK = 16;

export interface VideoStore extends Store {
  /** The file of the video of one minute. */
  longFile: string;
  /** The render of each video, by its title, the first version first. */
  renders: Record<string, string[]>;
}

function ffmpeg(...args: string[]) {
  execFileSync('ffmpeg', ['-loglevel', 'error', '-y', ...args]);
}

const H264 = ['-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p'];

/**
 * A video whose frames say their own number in the blocks of the top: white is one. `below`
 * draws the rest.
 */
function numbered(path: string, rate: string, seconds: number, below: string, more: string[] = []) {
  const bit = `if(mod(floor(N/pow(2,floor(X/${BLOCK}))),2),235,16)`;
  ffmpeg(
    ...['-f', 'lavfi', '-i', `nullsrc=size=${BITS * BLOCK}x256:rate=${rate}`, '-t', `${seconds}`],
    ...['-vf', `geq=lum='if(lt(Y,32),${bit},${below})':cb=128:cr=128`],
    ...H264,
    ...more,
    path,
  );
}

/** Something to look at, for the pictures of the screen. */
function sample(path: string, seconds: number) {
  ffmpeg(
    ...['-f', 'lavfi', '-i', 'testsrc2=size=270x480:rate=30', '-t', `${seconds}`],
    ...H264,
    path,
  );
}

export function makeVideoStore(folder: string): VideoStore {
  const content = join(folder, 'store');
  const env = {
    PATH: process.env.PATH,
    HOME: join(folder, 'home'),
    MCC_CONTENT_ROOT: content,
    MCC_STATE_DIR: join(folder, 'state'),
  };
  mkdirSync(env.HOME, { recursive: true });
  mkdirSync(content);

  const mcc = <Data>(...args: string[]): Data => {
    try {
      const output = execFileSync(MCC, args, { env, encoding: 'utf8', cwd: env.HOME });
      return (JSON.parse(output) as { data: Data }).data;
    } catch (error) {
      // The envelope says why.
      const { stdout } = error as { stdout?: string };
      throw new Error(`mcc ${args.join(' ')}: ${stdout}`, { cause: error });
    }
  };

  mcc('project', 'create', PROJECT, '--kind', 'generated');
  mcc('project', 'create', OTHER, '--kind', 'generated');
  mcc('video', 'create', 'ajeno', '--project', OTHER, '--date', '20261224');

  const renders: Record<string, string[]> = {};
  let made = 0;

  /** A video with its manifest and a way to add versions to it, as a render would. */
  function video(slug: string, title: string) {
    const created = mcc<{ video: { id: string } }>(
      ...['video', 'create', slug, '--project', PROJECT, '--date', '20261224', '--title', title],
    );
    const home = join(content, `projects/${PROJECT}/videos/20261224-${slug}`);
    const manifest = join(home, 'video.json');
    const update = (more: (read: { renders: unknown[] }) => object) => {
      const read = JSON.parse(readFileSync(manifest, 'utf8')) as { renders: unknown[] };
      writeFileSync(manifest, JSON.stringify({ ...read, ...more(read) }));
    };
    mkdirSync(join(home, 'renders'), { recursive: true });
    return {
      id: created.video.id,
      update,
      /** Its file, drawn by `draw`, and what says how it was made. */
      render(
        kind: 'preview' | 'final',
        seconds: number,
        frameRate: string,
        draw: (path: string) => void,
      ) {
        const version = (renders[title]?.length ?? 0) + 1;
        const name = `renders/v00${version}`;
        const path = join(home, `${name}.mp4`);
        draw(path);
        made += 1;
        const id = `rnd_${String(made).padStart(26, '0')}`;
        const sha256 = createHash('sha256').update(readFileSync(path)).digest('hex');
        update((read) => ({
          renders: [
            ...read.renders,
            {
              render_id: id,
              kind,
              version,
              path: `${name}.mp4`,
              sha256,
              duration_s: seconds,
            },
          ],
        }));
        writeFileSync(
          join(home, `${name}.json`),
          JSON.stringify({
            render_id: id,
            created_at: `2026-12-2${version}T09:30:00+00:00`,
            frame_rate: frameRate,
          }),
        );
        (renders[title] ??= []).push(id);
        return path;
      },
    };
  }

  const three = video('saturno', TITLES.versions);
  three.render('preview', 26, '30', (path) => sample(path, 26));
  three.render('final', 24, '30', (path) => sample(path, 24));
  // Only a video in review can be approved, and the way there needs a script and frames that
  // this store does not have: the state is written, and the approval is that of `mcc`.
  three.update(() => ({ status: 'review' }));
  const second = renders[TITLES.versions]?.[1] ?? '';
  mcc(
    ...['video', 'approve', three.id, '--project', PROJECT, '--render', second],
    ...['--by', 'owner', '--source', 'prueba', '--actor', 'owner'],
  );
  // A preview after it: it does not take the approval away.
  three.render('preview', 25, '30', (path) => sample(path, 25));

  video('a-30', TITLES.frames30).render('final', 4, '30', (path) => numbered(path, '30', 4, '128'));
  video('a-ntsc', TITLES.framesNtsc).render('final', 4.004, '30000/1001', (path) =>
    numbered(path, '30000/1001', 4.004, '128'),
  );
  // Noise below, which cannot be squeezed: the file is large enough to tell that only a part
  // of it has been read.
  const longFile = video('minuto', TITLES.long).render('final', 60, '30', (path) =>
    numbered(path, '30', 60, 'random(1)*255', ['-b:v', '4M', '-g', '30']),
  );
  video('roto', TITLES.broken).render('final', 3, '30', (path) =>
    writeFileSync(path, 'this is not a video\n'.repeat(100)),
  );
  video('vacio', TITLES.empty);
  return { env, content, longFile, renders };
}
