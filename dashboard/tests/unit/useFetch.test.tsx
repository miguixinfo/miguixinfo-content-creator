// @vitest-environment jsdom
// A question that is repeated while the one before is on its way.
import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Result } from '../../src/web/api.js';
import { useFetch } from '../../src/web/useFetch.js';

afterEach(cleanup);

describe('useFetch', () => {
  it('gives up the question before, so that nothing is kept twice', async () => {
    const answers: ((result: Result<string>) => void)[] = [];
    const signals: AbortSignal[] = [];
    const ask = (signal: AbortSignal) => {
      signals.push(signal);
      return new Promise<Result<string>>((done) => answers.push(done));
    };
    const keep = vi.fn();
    const { result } = renderHook(() => useFetch(ask, keep));
    expect(result.current.busy).toBe(true);

    act(() => result.current.retry());
    await act(async () => {
      for (const answer of answers) answer({ kind: 'ok', data: 'one', warnings: [] });
    });

    expect(signals.map((signal) => signal.aborted)).toEqual([true, false]);
    expect(keep).toHaveBeenCalledTimes(1);
    expect(result.current.busy).toBe(false);
  });
});
