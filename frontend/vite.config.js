import {defineConfig} from 'vite';
export default defineConfig({resolve:{dedupe:['react','react-dom']},build:{outDir:'../ui',emptyOutDir:true},server:{host:'127.0.0.1',port:17793,strictPort:true}});
