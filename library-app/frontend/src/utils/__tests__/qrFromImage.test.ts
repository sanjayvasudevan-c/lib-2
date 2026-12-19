jest.mock('jsqr', () => jest.fn(() => ({ data: 'LIB1:ACC-7' })));

import jsQR from 'jsqr';
import { decodeImageFile } from '../qrFromImage';

it('decodes the picked photo itself, scaled down, and reports nothing for an unreadable file', async () => {
  const ctx = { drawImage: jest.fn(), getImageData: jest.fn(() => ({ data: new Uint8ClampedArray(4) })) };
  (global as any).document = { createElement: () => ({ getContext: () => ctx }) };
  (global as any).createImageBitmap = jest.fn(async () => ({ width: 4096, height: 2048 }));
  expect(await decodeImageFile({} as Blob)).toBe('LIB1:ACC-7');
  expect(jsQR).toHaveBeenCalledWith(expect.anything(), 1024, 512);
  (global as any).createImageBitmap = jest.fn(async () => Promise.reject(new Error('not an image')));
  expect(await decodeImageFile({} as Blob)).toBeNull();
});
