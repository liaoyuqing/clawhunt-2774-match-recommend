import automator from 'miniprogram-automator';

const timer = setTimeout(() => {
  console.log('CONNECT_TIMEOUT after 8s');
  process.exit(3);
}, 8000);

automator
  .connect({ wsEndpoint: 'ws://devtools.invalid:9420' })
  .then(() => {
    clearTimeout(timer);
    console.log('CONNECTED');
    process.exit(0);
  })
  .catch((err) => {
    clearTimeout(timer);
    console.log('CONNECT_ERROR:', err && err.message);
    process.exit(2);
  });
