export type QrMatrix = readonly (readonly boolean[])[]

export interface QrDrawing {
  size: number
  path: string
}

export const qrQuietZone = 4

export async function qrMatrix(text: string): Promise<QrMatrix> {
  const { QRCodeEncoder, QRCodeDecoderErrorCorrectionLevel } = await import('@zxing/library')
  const matrix = QRCodeEncoder.encode(text, QRCodeDecoderErrorCorrectionLevel.M).getMatrix()
  const rows: boolean[][] = []
  for (let y = 0; y < matrix.getHeight(); y += 1) {
    const row: boolean[] = []
    for (let x = 0; x < matrix.getWidth(); x += 1) row.push(matrix.get(x, y) === 1)
    rows.push(row)
  }
  return rows
}

export function qrDrawing(matrix: QrMatrix, quiet = qrQuietZone): QrDrawing {
  const parts: string[] = []
  matrix.forEach((row, y) => {
    let start = -1
    for (let x = 0; x <= row.length; x += 1) {
      const dark = x < row.length && row[x] === true
      if (dark && start < 0) start = x
      if (!dark && start >= 0) {
        parts.push(`M${start + quiet} ${y + quiet}h${x - start}v1h-${x - start}z`)
        start = -1
      }
    }
  })
  return { size: matrix.length + quiet * 2, path: parts.join('') }
}
