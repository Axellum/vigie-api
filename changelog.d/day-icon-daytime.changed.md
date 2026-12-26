- **The weather code of a day is now the most severe of its daytime, 8:00 to 20:00 local time, instead of its 24 hours** (`daily[].code`, the zones and the
  frame, ADR 0127): a shower at 3:00 no longer makes a rainy day. In a trial on one year at 43 stations of France, half as many dry days were shown as
  rainy for the next day (22 a year instead of 44), and 3 % of the strong rains were missed instead of 2. A rain of the night alone stays in the hours
  and in the rain total of the day.
