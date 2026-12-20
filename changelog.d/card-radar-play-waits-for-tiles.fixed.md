- **The rain radar of the card's Map page plays its first loop with its images**: Play asked every image at once and stepped
  every 600 ms without waiting for them, so while the integration was still relaying their tiles, most images of the first loop
  could come empty. The newest image now stays shown until the oldest has its tiles, and each step waits for those of the next
  image, at most 1.8 s, as on the website.
