// vite의 «?raw» 가져오기 — 파일 글을 그대로 문자열로(시험이 wrangler.toml · src를 읽을 때)
declare module '*?raw' {
  const text: string;
  export default text;
}
